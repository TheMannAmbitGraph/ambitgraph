"""The OMNISCIENT NEXT embed — the graph-dive view as the UrCode
screen's content.

WHAT THIS MODULE IS: the five view modules plus the
seam that lets them live INSIDE the baked dashboard page — scoped tokens
from the one source (design_tokens.NEXT_EMBED), a data payload built from
the run's real artifacts, and the shell wiring, minus the pieces the page
already owns (the top menu and the theme switch).

THE DATA CONTRACT: results/edges.json +
results/symbols.json under the run dir — the written file shapes, never
an engine import. Includes dedup on (s, t, kind, resolved); calls dedup
on (s, t) with n_sites AGGREGATED — either population can carry duplicate
pairs, so both loops carry the guard.

SCOPE: this whole package is the UrCode screen's content; the pins in
tests/test_shell_urcode_next.py hold that arrangement and the older
pages beside it in place.
"""
import collections
import io
import json
import os

from . import _init_js
from .. import design_tokens as _dt
from .. import edges as _edges  # build_data's own "edges" is the local edge list
from .. import explain
from .. import explain_stage
from .. import families
from ..html_safe import script_json
from .. import langs
from ..symbols import (CALLABLE_KINDS, ENTRY_OBJECT_KINDS,
                       SYMBOL_ROW_FIELDS)

_DIR = os.path.dirname(os.path.abspath(__file__))
# ⛔ THESE FILES ARE CONCATENATED INTO ONE SCRIPT, so LOAD ORDER IS THIS PAGE'S
# ONLY IMPORT MECHANISM and this tuple IS the dependency declaration: a function
# declared at module scope is in scope only for the modules that FOLLOW it.
#
# escape.js FIRST, before everything: every view's markup sinks call escMarkup.
# Served anywhere but first, the views ahead of it draw unescaped values with no
# error to show for it.
# paths.js next: it answers where a file lives, and both the graph and the
# library ask it. Nothing in it depends on the panes.
# charts.js before library.js: it declares `CodeCharts`, which library.js calls.
# Served after library.js it would be a module-scope name used before it exists,
# which fails at page load and is invisible to any test that loads one module.
# objectcard.js between graph.js and library.js: it measures a card's text with
# graph.js's textW/fit, and it declares `ObjectCard`, which library.js calls.
# classdiagram.js after objectcard.js: every box it draws is ObjectCard's card,
# its text widths are graph.js's `textW`/`fit`, and its markup goes through
# escMarkup; it declares `ClassDiagram`, which only the bootstrap constructs.
# insideview.js after objectcard.js and before library.js: it measures and
# wraps with graph.js's width model and draws every card through `ObjectCard`,
# and it declares `InsideView`, which library.js constructs.
# wholemap.js after insideview.js: its function floor constructs `InsideView` the
# first time a file opens into its functions, and a class binding is in its dead
# zone until its module has run. It declares `WholeMap`, which only the bootstrap
# constructs.
_MODULES = ("escape.js", "paths.js", "charts.js", "graph.js",
            "objectcard.js", "classdiagram.js", "insideview.js", "wholemap.js",
            "library.js", "siderail.js", "filterpanel.js", "search.js")


def _read(name: str) -> str:
    return io.open(os.path.join(_DIR, name), encoding="utf-8").read()


def css_text() -> str:
    """The embed stylesheet (no token blocks — those are generated)."""
    return _read("next_embed.css")


def embed_css() -> str:
    """Everything the page's <style> carries for the embed: the scoped
    token blocks from the one source, then the module rules."""
    return _dt.css_next_embed() + "\n" + css_text()


def modules_js() -> str:
    return "\n".join(_read(m) for m in _MODULES)


def has_data(run_path: str) -> bool:
    res = os.path.join(run_path, "results")
    return (os.path.isfile(os.path.join(res, "edges.json"))
            and os.path.isfile(os.path.join(res, "symbols.json")))


def _routes_by_uid(run_path: str) -> dict:
    """The uids a dialect pack measured as ways into the app -> the route
    rows it recorded for each.

    Steps: read the run's dialect report if one was written, walk every
    pack's own facts, and collect each route row under its uid. The report
    is a WRITTEN FILE, read like edges.json -- the map package writes it and
    this package may not import that package.

    An absent, unreadable or malformed report answers {} rather than raising:
    the taxonomy's other rules read the uid alone and still decide, so a
    missing report costs one rule, never the page.
    """
    path = os.path.join(run_path, "product-dialect.json")
    try:
        report = json.load(io.open(path, encoding="utf-8"))
        facts = report.get("facts") or {}
    except Exception:
        return {}
    out = {}
    if not isinstance(facts, dict):
        return {}
    for pack_facts in facts.values():
        if not isinstance(pack_facts, dict):
            continue
        for row in pack_facts.get("routes") or ():
            uid = row.get("uid") if isinstance(row, dict) else None
            if isinstance(uid, str) and uid:
                out.setdefault(uid, []).append(row)
    return out


# The skip reasons whose paths a page may name: a document the scan left out
# for its extension, or because the include globs did not select it. Every
# other reason refuses its paths -- a secret-shaped file is redacted, so its
# name must not reach a page built to be sent. Both sides are written out so
# a reason the walk gains later is refused until it is placed in one of them.
ENUMERATED_SKIP_REASONS_ALLOWED = frozenset({"extension", "not_included"})
ENUMERATED_SKIP_REASONS_REFUSED = frozenset({
    "too_large", "minified", "secret", "excluded_dir", "excluded_glob",
    "binary", "unreadable"})


def _enumerated_paths(run_path: str) -> list:
    """Every path the scan saw, did not index, and may name on a page.

    Logic: reads the run's inventory.json skipped detail (a reason -> paths
    mapping) and keeps the paths of the reasons in
    ENUMERATED_SKIP_REASONS_ALLOWED only; an absent or malformed inventory
    answers [], so a file names no documents rather than guessing about a
    folder nobody enumerated. The documents layer filters this list and
    never looks at a disk.

    @param run_path: the run directory holding inventory.json (str)
    @return: repo-relative paths, bucket by bucket (list of str)
    """
    try:
        inventory = json.load(io.open(os.path.join(run_path, "inventory.json"),
                                      encoding="utf-8"))
        detail = inventory.get("skipped_detail") or {}
    except Exception:
        return []
    if not isinstance(detail, dict):
        return []
    paths = []
    for reason, value in detail.items():
        if reason not in ENUMERATED_SKIP_REASONS_ALLOWED or not isinstance(value, list):
            continue
        # each bucket is a list of repo-relative paths
        paths.extend(p for p in value if isinstance(p, str))
    return paths


def _family_rows() -> list:
    """The taxonomy as the screen's data: one row per family, in the order a
    board list shows them, each carrying what a board needs to label itself.

    The rows are DERIVED from the engine's own table on every build, never
    transcribed: a tenth family appears here the moment it exists, and a row
    can never name a family the cascade cannot produce.
    """
    return [{"key": key,
             "name": families.name(key),
             "letter": families.letter(key),
             "pigment": {"light": families.pigment(key, "light"),
                         "dark": families.pigment(key, "dark")},
             "definition": families.definition(key)}
            for key in families.KEYS]


def _distinguishing_labels(uids) -> dict:
    """Gives every file the shortest tail of its own path that no other
    file in this run shares, so two files named alike never read as one
    name on screen.

    A screen that shortens `api/app.py` and `web/app.py` to their last
    segment prints `app.py` twice, and a reader cannot tell the rows
    apart. Rather than let each screen shorten a path for itself, the
    name is decided once here and every screen reads it.

    Steps: try every file at one trailing segment. A file whose tail is
    its alone keeps it and is finished. Files that share a tail try
    again one segment longer, and keep going until each is alone. A file
    already showing its whole path cannot grow any further, so it keeps
    that whole path -- it is still distinct from the longer tails its
    rivals grow into, which carry more segments than it has.

    Returns the file's path mapped to the name to show for it.
    """
    labels = {}
    unresolved = list(uids)
    segments_shown = 1
    while unresolved:
        # every still-competing file's tail at this length, and who owns it
        owners_by_tail = {}
        for uid in unresolved:
            tail = "/".join(uid.split("/")[-segments_shown:])
            owners_by_tail.setdefault(tail, []).append(uid)
        contested = []
        for tail, owners in owners_by_tail.items():
            if len(owners) == 1:
                labels[owners[0]] = tail
                continue
            for uid in owners:
                # a file already showing every segment it has cannot grow
                if len(uid.split("/")) <= segments_shown:
                    labels[uid] = uid
                else:
                    contested.append(uid)
        unresolved = contested
        segments_shown += 1
    return labels


def _callers_for_name(name, uid, calls_here, idx):
    """Every recorded caller of one name, resolved through this file's own
    calls rows. Skip self-calls and callers outside the node index, sum a
    caller's sites across rows if it appears more than once, drop a caller
    whose count comes back zero (silence, not a zero entry), then sort by
    site count descending and by caller uid for a stable tie-break.
    Returns the (callers, sites) pair for that name."""
    totals = {}
    for row in calls_here:
        caller = row.get("caller_unit")
        if caller == uid or caller not in idx:
            continue
        n = row.get("sites_by_symbol", {}).get(name, 0)
        if n:
            totals[caller] = totals.get(caller, 0) + n
    ordered = sorted(totals.items(), key=lambda pair: (-pair[1], pair[0]))
    return [[idx[caller], n] for caller, n in ordered], sum(totals.values())


def _unattributed(uid, calls_here, fns, idx, uid_at):
    """The calls into this file that no listed function accounts for.
    Sum each caller's sites over the file's own call rows, subtract the
    sites its listed functions carry (a same-name group counted once), and
    keep what is left, sorted by site count descending then caller uid, so
    the function rows plus this list always equal the file's called_by."""
    left = {}
    for row in calls_here:
        caller = row.get("caller_unit")
        if caller != uid and caller in idx:
            left[caller] = left.get(caller, 0) + row.get("n_sites", 0)
    # a same-name group's callers sit on its designated row alone, so
    # reading every row already counts each name exactly once
    for fn in fns:
        for caller_index, n in fn.get("callers", []):
            caller = uid_at[caller_index]
            left[caller] = left.get(caller, 0) - n
    remaining = sorted(((caller, n) for caller, n in left.items() if n > 0),
                       key=lambda pair: (-pair[1], pair[0]))
    return [[idx[caller], n] for caller, n in remaining]


# The screen's name for a producer field where the two differ. ONE entry, kept
# here rather than inline so a reader can COUNT the places two names mean one
# fact: the producer records `signature`, and the page's readers read `sig`.
_ROW_RENAMES = {"signature": "sig"}

# What a row carries when an arm recorded nothing for a field EVERY row has,
# and whether a falsy recorded value is coerced to that same default. Both
# idioms are in use: a
# missing name reads "?", a missing line sorts as 0, and a None signature or
# doc becomes "". This is per-field knowledge, so it cannot be derived -- but
# it is a DEFAULTS table, not a field list. The field list comes from the
# producer.
_ROW_DEFAULTS = {
    "name": ("?", False),
    "kind": ("", False),
    "signature": ("", True),
    "line": (0, False),
    "doc": ("", True),
}


def _row_from_symbol(sym):
    """One symbol's row, its fields ENUMERATED from the producer's declaration.

    ⛔ THE FIELD NAMES ARE NOT TYPED HERE. `symbols.SYMBOL_ROW_FIELDS` declares
    every field an arm may record, and this copies whatever it declares, so a
    field added to any arm reaches the payload in the SAME change instead of
    being dropped in silence: a hand-typed list fails nothing when it omits a
    declared field, the page simply never shows it.

    A CONDITIONAL FIELD RIDES ONLY WHERE ITS ARM RECORDED IT. Emitting every
    declared field on every row would add mostly-empty keys to every function in
    the payload, against a shell weight this page is already measured against; and
    a key holding "" would say "the arm recorded nothing here" in a way no
    reader could tell from "this arm never records it at all".
    """
    row = {}
    # ⛔ THE PRODUCER'S ORDER, AND IT IS LOAD-BEARING. `SYMBOL_ROW_FIELDS` is
    # an ordered tuple carrying the sequence the arms emit, so iterating it
    # directly is both stable and meaningful: the page shows a row's fields
    # identity first, then position, then detail, exactly as the extractors
    # build them.
    #
    # ⚑ DO NOT WRAP THIS IN `sorted(...)`. The producer declares its own
    # order, so re-sorting here would throw that order away and substitute an
    # ARBITRARY alphabetical sequence. (Iterating an unordered container would
    # walk the names in HASH ORDER, which varies with PYTHONHASHSEED between
    # processes, and the artifact would stop being byte-identical across
    # seeds, which the determinism pin at tests/test_map_dialects.py catches
    # by rendering in two subprocesses and comparing.)
    #
    # ⚑ AND DO NOT RETYPE THE SEQUENCE HERE. A tuple written out in this
    # function would be a second copy of the declaration, free to drift from it
    # in silence. Read the order from the producer or not at all.
    for field in SYMBOL_ROW_FIELDS:
        key = _ROW_RENAMES.get(field, field)
        if field in _ROW_DEFAULTS:
            default, coerce_falsy = _ROW_DEFAULTS[field]
            value = sym.get(field, default)
            row[key] = (value or default) if coerce_falsy else value
        elif field in sym:
            row[key] = sym[field]
    return row


def _function_rows(uid, lang, lane, syms, calls_by_callee, ambiguous_by_lang,
                   counts_available, idx, uid_at, name_min_length=None,
                   call_target_kinds=None, untraced_names_by_lang=None,
                   within_counts=None, within_by_caller=None,
                   within_measured=False):
    """Split one file's symbol rows into the definitions a reader opens and
    everything else. Sort by line (stable, so same-line symbols keep
    extraction order), then route each row by its KIND alone: a callable
    kind, or a non-callable kind a reader opens and reads
    (`ENTRY_OBJECT_KINDS`), goes to fns; everything else -- database
    objects, bindings, members listed under their owner -- goes to others.
    Group the CALLABLE fns rows by name so a name defined more than once
    shares one caller lookup and carries every line the group was defined
    on.

    A non-callable fns row joins no same-name group -- a group hands one
    name's callers to one designated row, and a definition is not a line a
    call lands on. It does keep the callers the engine resolved for its own
    name, but only where no callable in the file shares that name: a class
    is constructed and the engine records that against the name, while a
    shared name means the call reached the callable and the lookup cannot
    tell the two apart.

    Per CALLABLE fns row, in order: a name whose last '::' part is shorter than
    `name_min_length` (the bound the run traced under) was never traced,
    so its row carries that bound and no other caller state. Else, when
    `lane` holds and the run recorded per-name counts, a row whose kind is
    not one of `call_target_kinds[lang]` (a declared list), or whose name
    is listed in `untraced_names_by_lang[lang]`, was never resolved by
    that lane's own pool -- its row carries only name/kind/sig/line/doc
    plus "untraced" (which reason), never callers/sites/
    ambiguous_definers/same_name_lines: an empty caller list would claim a
    measurement this run never made. Otherwise attach callers/sites (same
    `lane`-and-counts gate) to the name's designated row -- its one traced
    row at module scope, where the in-file lane resolves a call, else its
    first traced row -- and point every other traced row of the name at it
    (same_name_of). Another file's calls ride the designated row only where
    an import can reach it: where the arm records scopes, only a row bound
    at module scope. A nested designated row carries an empty caller list,
    and another file's call by its name -- which builds a module-level
    class of that name, say -- stays among the file's unattributed calls.
    Where the lane counts in-file calls, the designated row carries them as
    inside {sites, by} when it is that module-scope row;
    when no single module-scope row exists, the calls it recorded under the
    name are kept as inside {untied}, tied to no definition. Attach
    ambiguous_definers wherever the name's
    pool says more than one file defines it, independent of whether
    callers were attached.
    Returns (fns, others, fn_note, unattributed)."""
    call_target_kinds = call_target_kinds or {}
    untraced_names_by_lang = untraced_names_by_lang or {}
    rows = []
    for s in syms:
        rows.append(_row_from_symbol(s if isinstance(s, dict) else {"name": str(s)}))
    rows.sort(key=lambda r: r["line"])

    calls_here = calls_by_callee.get(uid, [])

    # the callable names defined in this file. MEMBERSHIP does not consult
    # it -- that is decided by kind below -- but caller ATTRIBUTION must:
    # the engine resolves a call to a NAME, so where a callable here
    # shares a definition's name, the call reached the callable and the
    # definition must not be handed its callers
    callable_names = {row["name"] for row in rows
                      if row["kind"] in CALLABLE_KINDS}

    # membership is decided by KIND and nothing else: a callable, or a
    # non-callable definition a reader opens and reads. What calls a row's
    # name is not consulted -- a definition is here because of what it IS,
    # and a row no caller mentions is not thereby a lesser definition
    fns_raw, others = [], []
    for row in rows:
        if row["kind"] in CALLABLE_KINDS or row["kind"] in ENTRY_OBJECT_KINDS:
            fns_raw.append(row)
        else:
            others.append(row)

    # a same-name group speaks for one NAME'S CALLS, so only a callable row
    # can lend a line to one. A struct sharing a function's name is a
    # different thing spelled the same way, not a second place that call
    # could land, and listing its line would widen the group to a definition
    # no call reaches
    lines_by_name = {}
    for row in fns_raw:
        if row["kind"] in CALLABLE_KINDS:
            lines_by_name.setdefault(row["name"], []).append(row["line"])

    # how many entries answer to each name. A definition is handed its name's
    # callers only where that name belongs to it alone -- the callable path
    # settles a shared name by designating one row to speak for the group,
    # and a definition has no such designation, so two classes of one name
    # would each be handed the same callers and the page would count the
    # call twice.
    #
    # ⚠ THIS GUARD IS NOT DEAD WEIGHT, though a full scan never exercises it.
    #
    # END TO END the call resolver upstream does not link a call to a name
    # its target file defines twice, so no such caller list reaches here
    # through a full scan.
    #
    # AT THIS FUNCTION'S OWN INPUT BOUNDARY it is the only thing standing
    # between a resolved call and two definitions each printing a caller
    # sentence for it; the pin
    # `test_a_resolved_call_to_a_twice_defined_name_is_credited_at_most_once`
    # fails without it ("one resolved call is credited to 2 of the name's
    # definitions"). The producer reads STORED ARTIFACTS, not the resolver, and
    # an artifact set carrying that call row is well-formed by its contract
    # whatever the resolver emits. The two layers are free to
    # change independently, and this one answers for its own input.
    entries_per_name = collections.Counter(row["name"] for row in fns_raw)

    def _untraced_reason(row):
        """Why the scan never traced this row, in the order the page states
        it: a name shorter than the bound the run traced under, then a kind
        this language does not trace, then a name the engine holds rather
        than guess which definition a call reaches. Returns None for a row
        the scan did trace -- and for every row of a run with no measured
        lane, where the question does not arise at all."""
        if not (lane and counts_available):
            return None
        # the engine traces a qualified C++ name by its last part
        traced_part = row["name"].rsplit("::", 1)[-1]
        if name_min_length and len(traced_part) < name_min_length:
            return "short"
        pool_kinds = call_target_kinds.get(lang)
        if pool_kinds is not None and row["kind"] not in pool_kinds:
            return "kind"
        if row["name"] in untraced_names_by_lang.get(lang, ()):
            return "name"
        return None

    # only a callable row is asked why it went untraced; for a definition the
    # question does not arise, since no call was ever looking for it
    reasons = [_untraced_reason(row) if row["kind"] in CALLABLE_KINDS else None
               for row in fns_raw]
    # the lines a same-name group speaks for. An untraced row keeps its own
    # sentence and joins no group, so it never lends its line to one
    traced_lines_by_name = {}
    for row, reason in zip(fns_raw, reasons):
        if reason is None and row["kind"] in CALLABLE_KINDS:
            traced_lines_by_name.setdefault(
                row["name"], []).append(row["line"])

    # the one row each name's in-file count belongs to. The in-file lane
    # counts a call only where it resolves to the name's single
    # module-scope definition, so its count belongs to the one traced
    # callable row bound at module scope -- an empty scope, or no scope where
    # the arm records none -- and to no row when there is not exactly one
    # such row: a nested definition that merely comes first by line is
    # another function
    module_rows = {}
    for row, reason in zip(fns_raw, reasons):
        if (reason is None and row["kind"] in CALLABLE_KINDS
                and row.get("scope", "") == ""):
            module_rows.setdefault(row["name"], []).append(row)
    count_row = {name: rows_here[0] for name, rows_here in module_rows.items()
                 if len(rows_here) == 1}
    # the row that speaks for each name: the row its in-file count belongs
    # to, else the first one traced
    designated = {}
    for row, reason in zip(fns_raw, reasons):
        if reason is None and row["kind"] in CALLABLE_KINDS:
            designated.setdefault(row["name"], count_row.get(row["name"], row))

    def _reached_from_other_files(row):
        """Whether another file's call by this row's name can land on it.

        An import reaches only a name the file binds at module level, so a
        row whose arm records its scope is reached only when it is bound at
        module scope; a definition inside a function or a class never is,
        whatever the module binds under its name. A row of an arm that
        records no scope cannot be told apart and is taken as reached, as
        the cross-file lane resolved it."""
        return row.get("scope", "") == ""

    caller_cache = {}
    fns = []
    for row, reason in zip(fns_raw, reasons):
        out = dict(row)
        name = row["name"]
        if row["kind"] not in CALLABLE_KINDS:
            # An entry object joins no same-name group: a group is CALL
            # ATTRIBUTION, handing one name's callers to one designated row,
            # and a definition is not a line a call lands on.
            #
            # It DOES keep the callers the engine resolved for its name, on
            # one condition -- that no callable here shares that name. A class
            # is constructed, and the engine records that call against the
            # name; dropping it would hide a reader's answer to "who builds
            # this". Where a callable does share the name, the call reached
            # the callable, and the lookup is by name alone and cannot tell
            # the two apart -- so the definition is given nothing rather than
            # the other row's callers.
            if (lane and counts_available and name not in callable_names
                    and entries_per_name[name] == 1):
                if name not in caller_cache:
                    caller_cache[name] = _callers_for_name(
                        name, uid, calls_here, idx)
                callers, sites = caller_cache[name]
                if callers:
                    out["callers"], out["sites"] = callers, sites
            definers = ambiguous_by_lang.get(lang, {}).get(name)
            if definers:
                out["ambiguous_definers"] = definers
            fns.append(out)
            continue
        if reason == "short":
            out["short_name_min"] = name_min_length
            fns.append(out)
            continue
        if reason is not None:
            out["untraced"] = reason
            fns.append(out)
            continue
        if lane and counts_available:
            if row is not designated[name]:
                # the group's designated row already carries this name's
                # callers; this row points at it instead of repeating them
                out["same_name_of"] = designated[name]["line"]
                fns.append(out)
                continue
            if name not in caller_cache:
                caller_cache[name] = _callers_for_name(
                    name, uid, calls_here, idx)
            # a row no import can reach is credited with no other file's
            # call: the measured answer for it is none
            out["callers"], out["sites"] = (caller_cache[name]
                                            if _reached_from_other_files(row)
                                            else ([], 0))
            # uses inside this same file, for a lane that counts them. Only
            # a row traced this far gets the key: a short or untraced name
            # was never counted, so a zero here would claim a look that
            # never happened
            # each calling function with its uses, most uses first, a tie
            # broken by name, so the line the page draws from this list is
            # stable between scans
            by_calling_function = [
                [calling_function, n_uses]
                for calling_function, n_uses
                in sorted((within_by_caller.get(name) or {}).items(),
                          key=lambda pair: (-pair[1], pair[0]))]
            if within_measured and by_calling_function and count_row.get(name) is not row:
                # the lane recorded calls under this name, and no one
                # module-level definition of it is a traced row here (a
                # module-level class shares the name with a nested
                # function, or two module-level rows share it): the calls
                # stay counted, tied to no definition, so no line is drawn
                # into this row and no use is credited to it
                out["inside"] = {"untied": by_calling_function}
            elif within_measured:
                inside = {"sites": within_counts.get(name, 0)}
                if by_calling_function:
                    inside["by"] = by_calling_function
                out["inside"] = inside
        definers = ambiguous_by_lang.get(lang, {}).get(name)
        if definers:
            out["ambiguous_definers"] = definers
        # a measured lane groups only the rows it traced; without one no row
        # was traced and the whole name is still one group to the reader
        group_lines = (traced_lines_by_name.get(name, [])
                       if lane and counts_available else lines_by_name[name])
        if len(group_lines) >= 2:
            out["same_name_lines"] = sorted(group_lines)
        fns.append(out)

    fn_note = None
    if fns:
        if not lane:
            ext = os.path.splitext(uid)[1].lower()
            fn_note = ("The scan does not trace calls between functions "
                       f"in {ext} files, so no callers are listed here.")
        elif not counts_available:
            fn_note = ("This scan was made before per-function callers "
                       "were recorded, so no callers are listed here; "
                       "scan again to see them.")
    # None where the lane was never measured, a list where it was -- an
    # empty list says every call landed on a listed function, which is a
    # different fact from a scan that could not look at all
    unattributed = None
    if lane and counts_available:
        unattributed = _unattributed(uid, calls_here, fns, idx,
                                     uid_at)
    return fns, others, fn_note, unattributed


def _lane_limits(lang: str, edge_coverage: dict) -> list:
    """What ONE language lane does not follow, as plain sentences, decided
    here rather than shipped as engine prose.

    Steps: the Python lane names the calls it makes on objects, and, only
    when the run counted some, how many imports it could not follow past a
    package that merely passes a name along; the JavaScript lane names
    namespace calls and re-exporting files; both lanes name the short-alias
    bound the run traced under; the Python lane names files it could not
    parse. A lane with nothing to disclose returns an empty list.

    The page shows these twice over -- once per file for the file's own
    lane, once for the whole run -- so both readings come from here and a
    reader never meets two wordings of one limit. Every word that follows a
    count takes its number from explain.count_word."""
    word = explain.count_word
    limits = []
    if lang == "py":
        limits.append(
            "In Python files, calls on objects (object.name()) are not "
            "traced.")
        # a package that only passes a name along gives the import nothing
        # to follow. The engine counts those calls, so this sentence is
        # told with its figure, and only by a run that counted one
        hidden = edge_coverage.get("py_call_not_defined_in_target", 0)
        if hidden:
            limits.append(
                f"{hidden} {word(hidden, 'call', 'calls')} in Python "
                f"files {word(hidden, 'imports', 'import')} a name "
                f"from a package that only re-exports it, and "
                f"{word(hidden, 'is', 'are')} not followed to the "
                f"file that defines it.")
    if lang == "js":
        limits.append(
            "In JavaScript and TypeScript files, calls written as "
            "namespace.name() are not traced.")
        limits.append(
            "A call to a name imported through a file that only "
            "re-exports it is not traced.")
    bound = edge_coverage.get("call_name_min_length")
    if lang in ("py", "js") and bound is not None:
        limits.append(
            f"A call made through a local alias shorter than {bound} "
            f"characters is not traced.")
    if lang == "py":
        parse_errors = edge_coverage.get("parse_errors", 0)
        if parse_errors:
            # the verb agrees with "calls", which is plural whatever the
            # count of files; only the noun and the pronoun follow the count
            limits.append(
                f"{parse_errors} Python "
                f"{word(parse_errors, 'file', 'files')} could not be parsed, "
                f"so calls from {word(parse_errors, 'it', 'them')} are not "
                f"traced.")
    return limits


def _call_limits(edge_coverage: dict, caps: dict, present_langs: set) -> list:
    """The whole run's call-tracing limits, each as a row carrying the
    sentence AND the lanes it belongs to.

    Steps: walk the lanes in a fixed order so the list reads the same
    between runs; give each lane's sentences a row; where two lanes produce
    the SAME sentence, ADD the second lane to the row already there rather
    than telling it twice or crediting it to the first lane alone; then
    append the limits that belong to no single lane, whose `lanes` is
    empty. Each sentence appears only when its cause applies to this run;
    an older run (no per-name counts) is the caller's job to gate before
    calling this at all.

    Why `lanes` is a LIST and not one lane: the short-alias sentence is
    produced identically by Python and JavaScript, so a single-valued tag
    would credit it to whichever lane was walked first and state a scope
    that differs from the conditions producing it -- the page could then
    filter a lane's limits and silently lose a sentence that lane really
    carries. An empty list means the limit is the run's, not a lane's.
    """
    limits = []
    # a fixed lane order, so the list reads the same between runs whatever
    # order the scan happened to meet the languages in
    for lang in ("py", "js"):
        if lang not in present_langs:
            continue
        for sentence in _lane_limits(lang, edge_coverage):
            for row in limits:
                if row["sentence"] == sentence:
                    row["lanes"].append(lang)
                    break
            else:
                limits.append({"sentence": sentence, "lanes": [lang]})
    units_capped = caps.get("units_capped", 0)
    if units_capped:
        cap = caps.get("calls_per_unit")
        word = explain.count_word
        # a ceiling on how many targets one file records, which is a
        # property of the run rather than of any language: lanes stays empty.
        # The verb and "their" follow the capped files; "other files",
        # "targets" and "are recorded" follow the cap
        limits.append({"sentence": (
            f"{units_capped} {word(units_capped, 'file calls', 'files call')} "
            f"more than {cap} other {word(cap, 'file', 'files')}; only "
            f"{word(units_capped, 'its', 'their')} {cap} "
            f"most-called {word(cap, 'target is', 'targets are')} recorded."),
            "lanes": []})
    return limits


def _structure_lane(run_path: str, filename: str, rows_key: str, extra_keys=()):
    """One structure lane's rows for this run, grouped by file, beside the
    languages that lane actually read.

    The lane's own coverage names the languages it read, which is what tells a
    file in an unread language apart from a file that was read and held
    nothing. Those two reach the page as different states and never as the same
    empty carrier.

    An absent, unreadable or malformed artifact answers None, read by the caller
    as the whole lane being missing: every file then carries no carrier at all,
    rather than an empty one claiming the lane looked and found nothing. This is
    how a run written before the lane existed still builds a page.

    @param run_path: the run directory (str)
    @param filename: the artifact's name under the run's results folder (str)
    @param rows_key: the artifact's OWN top-level key for its rows, which is not
        always the name the rows go by on the page (str)
    @param extra_keys: the artifact's other top-level keys to carry whole, each
        only where the artifact holds it (tuple of str)
    @return: the languages read, the languages whose relations were measured,
        the rows per file uid, the text cap the lane applied where it reported
        one, the files it could not read with each one's reason, the lane's
        blind counts (what it could not read, by class), and the extra keys
        found, or None (dict or None)
    """
    path = os.path.join(run_path, "results", filename)
    try:
        artifact = json.load(io.open(path, encoding="utf-8"))
    except Exception:
        return None
    if not isinstance(artifact, dict):
        return None
    coverage, rows = artifact.get("coverage"), artifact.get(rows_key)
    if not isinstance(coverage, dict) or not isinstance(rows, list):
        return None
    shaped = coverage.get("languages_shaped")
    if not isinstance(shaped, list):
        return None
    by_uid = {}
    for row in rows:
        # a row that names no file cannot be placed, and placing it anywhere
        # would put one file's structure on another's page
        if isinstance(row, dict) and isinstance(row.get("unit"), str):
            by_uid.setdefault(row["unit"], []).append(row)
    # the cut the lane itself applied, where it reported one: the page puts it
    # beside its own cut so a reader can tell which of the two shortened a label
    bounds = coverage.get("bounds")
    cap = bounds.get("text_cap") if isinstance(bounds, dict) else None
    # the languages whose relations the lane measured. An artifact that does
    # not say was written when every language it read had them measured, so
    # its read languages are its related ones
    related = coverage.get("languages_related", shaped)
    if not isinstance(related, list):
        return None
    # the files of a read language the lane could not read, each with its
    # reason, where it reported them; a file page says that reason
    blind = coverage.get("blind_by_uid")
    # what the lane could not read, counted by class; None where the artifact does not say,
    # which is never read as nothing unread
    blind_counts = coverage.get("blind")
    return {"shaped": set(shaped), "related": set(related), "rows": by_uid,
            "text_cap": cap, "blind": blind if isinstance(blind, dict) else {},
            "blind_counts": blind_counts if isinstance(blind_counts, dict) else None,
            # each extra key the artifact holds, carried as the artifact wrote it
            "extra": {key: artifact[key] for key in extra_keys if key in artifact}}


def _shapes_carrier(symbol_rows: list, shape_rows) -> tuple:
    """The shapes one file publishes to the page, and the refusals it counted.

    Logic: a shape row is matched to a definition by NAME, and the two lines
    must then corroborate each other. A name bound more than once IN ONE SCOPE is
    refused before any matching, because the name is not a key there and picking
    one of the bindings draws a confident wrong picture beside the other. A name
    two different scopes each bind once is NOT that collision: both bindings
    stand, and the line tells them apart, which is how two sibling classes' own
    `__init__` each reach their row. A shape naming no definition at all is
    refused as an orphan. A shape whose name matches no binding's line is refused
    too: the source has moved under the artifact, and attaching by name under a
    binding's line would paper the drift over instead of showing it. What
    survives is published under the decimal string of the DEFINITION's own line,
    which is the line the page holds when it looks a shape up -- and it is the
    definition's line rather than the artifact's because it is published only
    after being proven equal to one.

    The scope is an equality key and nothing more: two rows share a scope exactly
    when their definitions are bound in the same scope, within one file. Rows that
    carry no scope all compare equal, so a run from an engine that never wrote the
    field falls back to refusing any repeated name in the file. That is the older,
    wider rule, and the fallback is deliberately in that direction: it refuses
    drawings it could have made, rather than making one that could be wrong.

    The fourth refusal is about the KEY rather than the match. Two definitions
    of DIFFERENT names on ONE physical line each resolve correctly and each
    corroborate, so nothing above catches them -- but they share one attachment
    key, and publishing both keeps whichever is written last and loses the other
    with no error raised anywhere. Both are refused instead, because keeping one
    means the page draws one function's picture under a key the reader will read
    as the other's.

    Each refusal is counted rather than dropped, so the page can say it measured
    nothing to draw instead of showing an empty drawing.

    @param symbol_rows: the definitions the scan recorded for this file, each
        carrying a name, a line, and the scope identity its binding sits in
        (sequence of dicts)
    @param shape_rows: the shape lane's rows for this file (sequence of dicts)
    @return: the carrier keyed by decimal line string, and the counts of the
        four refusal causes (tuple of dict and dict)
    """
    refused = {"same_name": 0, "disagreement": 0, "orphan": 0, "one_line": 0}
    lines_by_name = {}
    scopes_by_name = {}
    definitions_on_line = {}
    for symbol in symbol_rows:
        if isinstance(symbol, dict):
            name, line = symbol.get("name"), symbol.get("line")
            # every line a name is bound on, so a shape can be matched to the
            # binding that shares its line rather than to the name alone
            lines_by_name.setdefault(name, []).append(line)
            # and the scope each of those bindings sits in, which is what tells
            # one scope binding a name twice from two scopes binding it once each.
            # A row with no scope is read as module scope rather than as a scope
            # of its own, so a run whose rows carry the field unevenly refuses a
            # name it cannot place instead of attaching it somewhere plausible
            scopes_by_name.setdefault(name, []).append(symbol.get("scope") or "")
            # and how many definitions each line carries, which is the count the
            # attachment key cannot represent: the key is the line alone
            definitions_on_line[line] = definitions_on_line.get(line, 0) + 1
    # the names some one scope binds more than once, decided once for the file: a
    # repeated scope among a name's bindings is exactly that collision
    same_scope_names = {name for name, scopes in scopes_by_name.items()
                        if len(scopes) != len(set(scopes))}
    carrier = {}
    for row in shape_rows:
        name, def_line = row.get("name"), row.get("def_line")
        lines = lines_by_name.get(name) or ()
        if name in same_scope_names:
            refused["same_name"] += 1
        elif not lines:
            refused["orphan"] += 1
        elif def_line not in lines:
            refused["disagreement"] += 1
        elif definitions_on_line.get(def_line, 0) > 1:
            # resolved and corroborated, and still refused: the line it would be
            # published under is not this definition's alone
            refused["one_line"] += 1
        else:
            carrier[str(def_line)] = row
    return carrier, refused


def _attach_structure(node: dict, symbol_rows: list, shapes_lane,
                      objects_lane) -> None:
    """Puts the structure carriers on one file node, in one of three states.

    A lane that never read this file's language leaves NO field, a lane that
    read it and found nothing leaves an empty one, and a lane that resolved rows
    leaves them. The three stay distinguishable because the page says the first
    of them once per file, and a reader told a measured nothing and an unmeasured
    nothing in the same words cannot tell which it was given. The object lane's
    relation counts ride only where it measured relations for the language.

    @param node: the file node being assembled, modified in place (dict)
    @param symbol_rows: the definitions the scan recorded for this file (list)
    @param shapes_lane: the shape lane's rows and languages, or None (dict/None)
    @param objects_lane: the object lane's rows and languages, or None (dict/None)
    @return: None -- the node is modified in place
    """
    lang, uid = node["lang"], node["id"]
    if shapes_lane is not None and lang in shapes_lane["shaped"]:
        carrier, refused = _shapes_carrier(symbol_rows,
                                           shapes_lane["rows"].get(uid, ()))
        node["shapes"], node["shapes_refused"] = carrier, refused
        # a file of a read language that the lane could not read carries why
        if isinstance(shapes_lane["blind"].get(uid), str):
            node["shapes_blind"] = shapes_lane["blind"][uid]
    if objects_lane is not None and lang in objects_lane["shaped"]:
        # declaration order decides which parent's method wins, so the artifact's
        # own order is carried through rather than sorted into any other one
        rows = list(objects_lane["rows"].get(uid, ()))
        node["objects"] = rows
        if lang not in objects_lane["related"]:
            # members read, relations not measured: no count, never a zero
            return
        # counted here rather than read, because the artifact states these per
        # PACKAGE and the page says them per file. A file whose relations were
        # measured states its zero: counting rows on a page cannot tell a file
        # with no relations from a file nobody read, and those are different
        # facts
        node["objects_relations"] = {
            "inheritance": sum(len(row.get("bases_resolved") or ())
                               for row in rows),
            "composition": sum(len(row.get("holds") or ()) for row in rows)}


def _carried_words(run_path: str) -> dict:
    """The model-written words a run's checking pass accepted, per file.

    Logic: reads the run's carried file, which the engine writes on every scan
    after checking each line against the current rules and graph, and never
    the run's own explain results, which an assistant may write unchecked.
    Per file it keeps the accepted definition lines by `<name>@<line>` key,
    the accepted card, and the tool recorded as that file's own producer. An
    absent, unreadable or malformed file answers {}, so a run with nothing
    accepted builds the payload it always built.

    @param run_path: the run directory (str)
    @return: uid -> {"lines": {key: line}, "card": str or None,
             "by": str or None} (dict)
    """
    try:
        carried = json.load(io.open(
            os.path.join(run_path, explain_stage.CARRIED_FILE), encoding="utf-8"))
    except Exception:
        return {}

    def _map(value):
        return value if isinstance(value, dict) else {}

    def _text(value):
        # only a non-empty string is words; anything else shows nothing
        return value if isinstance(value, str) and value else None

    carried = _map(carried)
    explained = _map(_map(carried.get("definitions")).get("explained"))
    files = _map(carried.get("explanations"))
    producers = _map(carried.get("producers"))
    return {uid: {"lines": {key: line for key, line
                            in _map(_map(explained.get(uid)).get("lines")).items()
                            if _text(line)},
                  "card": _text(_map(files.get(uid)).get("card")),
                  "by": _text(producers.get(uid))}
            for uid in set(explained) | set(files)}


def _attach_explained(node: dict, words) -> None:
    """Puts one file's accepted model-written words on its node, apart from
    the code's own.

    Logic: a definition row gains `explained` only when its key holds an
    accepted line and the row's own `doc` is empty -- the code's own words
    always win. The file's accepted card rides as `brief.explained`. The
    file's own producer rides as `explained_by`, and only where something is
    shown, so a mark never names a tool for a file it drew nothing for. A
    row's `doc` is never touched: words a model wrote travel on their own
    field, so every reader of `doc` keeps reading the author's words alone.

    @param node: the file node being assembled, its `fns` already split,
        modified in place (dict)
    @param words: this file's entry from _carried_words, or None (dict/None)
    @return: None -- the node is modified in place
    """
    if not words:
        return
    shown = False
    for row in node["fns"]:
        line = words["lines"].get("%s@%s" % (row["name"], row["line"]))
        if line and not row.get("doc"):
            row["explained"] = line
            shown = True
    if words["card"]:
        node["brief"] = {"explained": words["card"]}
        shown = True
    if shown and words["by"]:
        node["explained_by"] = words["by"]


class NumericFieldError(ValueError):
    """A run artifact's declared numeric field held something that is not a count.

    A ValueError subclass so a caller that only knows it is reading a possibly
    bad artifact can catch the general case, while one that wants to report
    THIS failure specifically can name it.
    """


# the artifact fields declared as counts, each read at exactly one place below
_COUNT_FIELDS = ("lines", "inbound", "n_sites")


def _count(mapping, key, label, run_path, default=0):
    """One declared numeric field, as an int, or a refusal naming it.

    ⛔ WHY REFUSE RATHER THAN COERCE. These fields reach markup sinks, and a
    field declared numeric was trusted for exactly that reason -- a number
    cannot carry an element. What arrives is whatever the producer wrote, and
    JSON carries a string in a field a schema calls a count, so a payload
    could execute from such a field. Coercing a bad value to zero
    would stop the attack and leave a page showing a figure a reader trusts and
    nobody wrote. A count that is not a count is the producer's contract
    broken; this layer reports it and declines to guess.

    The message names the FIELD and the RUN because those are the two facts
    needed to find the producer at fault. A refusal its reader cannot act on
    sends them to the renderer, which is the one place the defect is not.
    """
    if key not in mapping:
        return default                      # absence is legitimate
    value = mapping[key]
    # bool BEFORE int: `isinstance(True, int)` is True in Python, and a boolean
    # reaches a sink as the word `True`, which is not a count
    if isinstance(value, bool):
        pass
    elif isinstance(value, int):
        return value
    # JSON has one number type, so a producer emitting 10.0 still said ten;
    # a fractional count is a producer defect and not a rounding question
    elif isinstance(value, float) and value.is_integer():
        return int(value)
    raise NumericFieldError(
        "run %s: the artifact field %r is declared a count and holds %r (%s). "
        "A count is an int by the artifact's own contract, so the producer that "
        "wrote this run is at fault; it is refused here rather than rendered, "
        "because these fields reach the page and a value silently replaced "
        "would show a figure nobody wrote."
        % (run_path, label, value, type(value).__name__))


def _count_fields_or_refuse(S, E, run_path):
    """Validate every declared count ONCE, at the load, in place.

    One site on purpose. Coercing at each read would put the same decision in
    four places and leave the next reader of the artifact to remember a fifth;
    doing it here means everything downstream -- including the per-function
    caller tallies, which never see the run path -- reads values already proved
    to be ints.
    """
    for entry in S.get("files") or ():
        if isinstance(entry, dict):
            entry["lines"] = _count(entry, "lines", "lines", run_path)
    inbound = E.get("inbound")
    if isinstance(inbound, dict):
        for uid in list(inbound):
            inbound[uid] = _count(inbound, uid, "inbound", run_path)
    for row in E.get("calls") or ():
        if isinstance(row, dict):
            row["n_sites"] = _count(row, "n_sites", "n_sites", run_path,
                                    default=1)


def build_data(run_path: str, *, as_export: bool = False) -> dict:
    """The screen's data payload: nodes and edges, with the dedup guard
    applied to calls too (aggregate n_sites on a duplicate pair), plus the
    family every node belongs to and the taxonomy that labels the boards.

    `as_export` draws the payload for a page that TRAVELS, and its one
    difference is the location: a shareable file carries no root. The path
    is into one machine's disk, so in a file that leaves that machine it
    names its maker and offers a control that cannot work, having handed
    its reader a path to a disk they do not have. The root is emptied
    rather than the key removed, so an exported payload has the same shape
    as a run that recorded no location -- a state the page already draws,
    and already has pinned."""
    res = os.path.join(run_path, "results")
    E = json.load(io.open(os.path.join(res, "edges.json"),
                          encoding="utf-8"))
    S = json.load(io.open(os.path.join(res, "symbols.json"),
                          encoding="utf-8"))
    # before anything reads them: a field declared a count is an int here or
    # this run is refused by name. The sinks escape these values too, and the
    # two halves are independent on purpose -- either alone stops the known
    # attack, and the pair is what makes the class closed.
    _count_fields_or_refuse(S, E, run_path)
    repo = "this repo"
    # both names are bound BEFORE the read that fills them: the read is
    # allowed to fail -- a run directory need not carry a scan.json -- and
    # everything below returns these whether it succeeded or not. Bound
    # inside the try, the root would be unbound on exactly that path and the
    # payload builder would raise instead of building a page without a location.
    repo_root = ""
    # the scan config's extra scripts-folder names; anything but a list of
    # strings in the record leaves the built-in names to decide alone
    script_dirs = ()
    try:
        scan = json.load(io.open(os.path.join(run_path, "scan.json"),
                                 encoding="utf-8-sig"))
        # the whole location, kept beside the short name: a reader of the
        # page needs the path itself, not the folder's name alone
        repo_root = str(scan.get("repo", "")).rstrip("/\\")
        repo = os.path.basename(repo_root) or repo
        configured = scan.get("config")
        configured = (configured.get("script_dirs")
                      if isinstance(configured, dict) else None)
        if isinstance(configured, list) and all(isinstance(d, str) for d in configured):
            script_dirs = tuple(configured)
    except Exception:
        pass

    files, inb = S["files"], E.get("inbound", {})
    # the route facts a pack measured; the cascade's first rule reads them
    routes_by_uid = _routes_by_uid(run_path)
    # the two structure lanes, read once for the run. Each artifact names its
    # rows by its own key, which is not the name they go by on the page
    shapes_lane = _structure_lane(run_path, "function_shapes.json", "shapes")
    objects_lane = _structure_lane(run_path, "object_schema.json", "objects",
                                   extra_keys=("record_admission",))
    # the model-written words the run's checking pass accepted, per file
    carried = _carried_words(run_path)
    # the opening words the scan recorded, per file, for the explanation layer
    descs = {f["uid"]: f.get("desc") for f in files}
    nodes, idx, syms_by_node = [], {}, []
    for f in files:
        uid = f["uid"]
        idx[uid] = len(nodes)
        syms = f.get("symbols") or []
        syms_by_node.append(syms)
        names = []
        # the FULL list, never capped: the search promises every symbol
        # the scan named, and a capped list makes that promise a silent
        # lie for every symbol past the cap
        for s in syms:
            names.append(s.get("name", "?") if isinstance(s, dict)
                         else str(s))
        node = {"id": uid,
                "f": uid.split("/")[0] if "/" in uid else "(root)",
                "in": inb.get(uid, 0), "sy": len(syms),
                "ln": f.get("lines", 0), "syms": names,
                "lang": f.get("lang") or "",
                # the one taxonomy: decided here, read by the screen
                "fam": families.family_of(uid, routes_by_uid, script_dirs)}
        # what each structure lane read for this file, in one of three states
        _attach_structure(node, syms, shapes_lane, objects_lane)
        nodes.append(node)

    # the function floor: split each node's symbols into fns/others once
    # idx spans every file, so a caller past this node in the manifest
    # still resolves -- built from the run's own calls rows, never from
    # the deduped/aggregated edges list below
    calls_by_callee = collections.defaultdict(list)
    for r in E.get("calls", []):
        calls_by_callee[r.get("callee_unit")].append(r)
    # per-name counts exist only from an engine that records its tracing
    # bound; that key, not the call rows, dates the run, since an older
    # run with no call rows at all would otherwise pass for a new one
    edge_coverage = E.get("coverage", {})
    name_min_length = edge_coverage.get("call_name_min_length")
    counts_available = name_min_length is not None and all(
        "sites_by_symbol" in r for r in E.get("calls", []))
    ambiguous_by_lang = edge_coverage.get("ambiguous_names_by_lang", {})
    # absent (an older run) means no information -- no row is ever marked
    # untraced on that account, the same "absent is not false" posture
    # every other run-dated key in this function already carries
    call_target_kinds = edge_coverage.get("call_target_kinds") or {}
    untraced_names_by_lang = edge_coverage.get("untraced_names_by_lang") or {}
    # the run's own record of which languages it drew no call edges for
    # outranks the engine running now, whose lanes may since have changed
    run_absent = edge_coverage.get("languages_absent")
    known_langs = {spec.tag for spec in langs.LANGS}
    uid_at = {position: uid for uid, position in idx.items()}
    # the calls a file makes to its own definitions. The run names the
    # languages whose count is complete; a language outside that list was
    # not counted, so its rows carry no figure rather than a zero
    calls_within_file = E.get("calls_within_file") or {}
    callers_within_file = E.get("callers_within_file") or {}
    within_langs = set(edge_coverage.get("calls_within_file_langs") or ())
    for i, n in enumerate(nodes):
        lang = n["lang"]
        lane = (lang in known_langs and lang not in run_absent
                if run_absent is not None else lang in _edges._CALL_LANGS)
        fns, others, fn_note, unattributed = _function_rows(
            n["id"], lang, lane, syms_by_node[i], calls_by_callee,
            ambiguous_by_lang, counts_available, idx, uid_at,
            name_min_length=name_min_length,
            call_target_kinds=call_target_kinds,
            untraced_names_by_lang=untraced_names_by_lang,
            within_counts=calls_within_file.get(n["id"]) or {},
            within_by_caller=callers_within_file.get(n["id"]) or {},
            within_measured=lang in within_langs)
        n["fns"], n["others"] = fns, others
        _attach_explained(n, carried.get(n["id"]))
        if fn_note is not None:
            n["fn_note"] = fn_note
        if unattributed is not None:
            n["unattributed"] = unattributed
        # the limits of THIS file's lane, so its reader is not left to sift
        # the whole run's list for the ones that bear on the file in front
        # of them. A lane with nothing to disclose carries no key at all
        if lane and counts_available:
            lane_sentences = _lane_limits(lang, edge_coverage)
            if lane_sentences:
                n["lane_note"] = " ".join(lane_sentences)
        # a test file's functions are run by the runner, so the page says
        # once that no other file's call to them is expected
        if n["fam"] == "tests":
            n["test_note"] = ("This is a test file: the test runner calls "
                              "its functions, so no other file's call to "
                              "them is expected.")

    # the name each screen shows for a file: decided once, over the whole
    # run, so a file reads the same on every surface and no two files ever
    # read alike. A screen that shortened a path for itself would have to
    # do it against the handful of rows it happens to show, and the same
    # file would then read two ways on two screens.
    labels = _distinguishing_labels([n["id"] for n in nodes])
    for n in nodes:
        n["label"] = labels[n["id"]]

    edges, seen = [], set()
    for r in E.get("includes", []):
        s, t = r.get("src_file"), r.get("target_file")
        if s in idx and t in idx and s != t:
            key = (s, t, "i", bool(r.get("resolved")))
            if key in seen:
                continue
            seen.add(key)
            edges.append({"s": idx[s], "t": idx[t],
                          "k": "inc" if r.get("resolved") else "unp",
                          "w": 1})
    # calls: ONE edge per (caller, callee); a duplicate row's sites join
    # the first edge's weight rather than minting a second relationship
    call_at = {}
    for r in E.get("calls", []):
        s, t = r.get("caller_unit"), r.get("callee_unit")
        if s in idx and t in idx and s != t:
            k = (s, t)
            w = r.get("n_sites", 1)
            if k in call_at:
                edges[call_at[k]]["w"] += w
            else:
                call_at[k] = len(edges)
                edges.append({"s": idx[s], "t": idx[t], "k": "call",
                              "w": w})

    deg = collections.Counter()
    for e in edges:
        if e["k"] != "unp":
            deg[e["s"]] += 1
            deg[e["t"]] += 1
    for i, n in enumerate(nodes):
        n["d"] = deg.get(i, 0)

    # THE SENTENCE COUNTS FILES, so both of its numbers are counts of DISTINCT
    # files, gathered from the edges themselves. The run artifact's own
    # `inbound` number counts ROWS -- an include, a reference and a call from
    # one neighbour are three -- so handing it to a sentence whose words are
    # "N files import or call this one" would render three files where one
    # exists. `n["in"]` keeps the artifact's number for the counters that say
    # edges; these two are for the words that say files.
    reaches = collections.defaultdict(set)
    reached_by = collections.defaultdict(set)
    for e in edges:
        if e["k"] != "unp":
            reaches[e["s"]].add(e["t"])
            reached_by[e["t"]].add(e["s"])
    enumerated = _enumerated_paths(run_path)
    for i, n in enumerate(nodes):
        uid = n["id"]
        explanation = {"docs": explain.neighbourhood_docs(uid, enumerated),
                 "graph": explain.graph_sentence(
                     inbound_files=len(reached_by.get(i, ())),
                     outbound_files=len(reaches.get(i, ())))}
        words = explain.own_words(uid, descs.get(uid))
        # absent, not empty: a language the scan cannot read makes no claim
        if words is not None:
            explanation["own"] = words
        n["ex"] = explanation

    # an older run (no per-name counts) never dates its own limits, so it
    # carries none rather than a list computed against information it
    # never recorded
    call_limits = (
        _call_limits(edge_coverage, E.get("caps") or {},
                    {f.get("lang") for f in files})
        if counts_available else [])

    # what the scan never read. A function shown with no callers may simply
    # live in a repo whose callers were left out, so the page carries the
    # run's own exclusion record and a bounded zero cannot read as a
    # measured one. Only the bounds that excluded something are carried,
    # and their file lists are dropped: the page states how much was
    # missed, and the lists run to thousands of names on a real repo
    coverage_bounds = edge_coverage.get("coverage_bounds") or {}
    if "bounds" in coverage_bounds:
        read_coverage = {
            "known": True,
            "excluded": coverage_bounds.get("total_excluded", 0),
            "bounds": [{"bound": row["bound"],
                        "description": row.get("description", ""),
                        "excluded": row.get("excluded_count", 0)}
                       for row in coverage_bounds["bounds"]
                       if row.get("excluded_count")]}
    else:
        # a scan predating the record measured nothing, and a manufactured
        # zero here would be a claim the run never made
        read_coverage = {"known": False,
                         "note": coverage_bounds.get("note", "")}

    # the kind vocabulary the page needs to draw each entry in the shape its
    # kind calls for, sent from the one place it is declared. Sorted so two
    # runs of one scan write the same bytes
    kinds = {"callable": sorted(CALLABLE_KINDS),
             "entry_object": sorted(ENTRY_OBJECT_KINDS)}
    data = {"repo": repo, "root": "" if as_export else repo_root,
            "run": os.path.basename(run_path),
            "engine": E.get("engine", "?"), "nodes": nodes, "kinds": kinds,
            "edges": edges, "families": _family_rows(),
            "folders": collections.Counter(
                n["f"] for n in nodes).most_common(),
            "call_limits": call_limits,
            "read_coverage": read_coverage}
    # a cap nobody reported is left off rather than guessed at, so the page can
    # say the engine cut a label only where the engine said so
    if shapes_lane is not None and shapes_lane["text_cap"] is not None:
        data["text_cap"] = shapes_lane["text_cap"]
    # the rule that admitted every inferred record, carried whole so the page
    # says the run's own rule from its numbers; a run that states no rule carries none
    admission = objects_lane["extra"].get("record_admission") if objects_lane is not None else None
    if isinstance(admission, dict):
        data["record_admission"] = admission
    # how many Python files the objects lane could not read: it counts each refused Python file
    # once, under "py_" and the refusal's class, so the page never says a file it never read
    # holds no class or record; left off where the lane does not say
    blind = objects_lane["blind_counts"] if objects_lane is not None else None
    if blind is not None:
        data["unread_python_files"] = sum(
            count for refusal, count in blind.items()
            if str(refusal).startswith("py_") and isinstance(count, int))
    # the languages the run read function structure for, which a file page
    # names when its own language is not among them; absent when the run
    # carries no shape lane at all, which the page says in its own words
    if shapes_lane is not None:
        data["shapes_languages"] = sorted(shapes_lane["shaped"])
    return data


def render_screen(run_path: str, *, as_export: bool = False) -> str:
    """The next-shell section body — command row, rail, panes, and the
    scripts (modules + payload + wiring). The caller (shell.py) owns the
    absence branch; calling this without data is a build error.

    `as_export` is carried to the payload builder, where it decides the one
    thing that differs between a page served from a machine and a page sent
    away from it."""
    data = build_data(run_path, as_export=as_export)
    payload = script_json(data, separators=(",", ":"))
    return (
        '<div class="cp-next-shell">'
        '<div class="sh-top">'
        '<div class="sh-search"><span style="color:var(--dim)">&#8981;</span>'
        '<input id="sh-q" placeholder="Find a file — the map flies to it" '
        'aria-label="search"></div>'
        '<span class="fp-btn" id="sh-filter" role="button" tabindex="0">'
        'Filter ▾</span>'
        '<span class="sh-btn primary" id="sh-go" role="button" tabindex="0">'
        'Search</span>'
        '<div class="sh-stats">'
        '<span>FILES<b id="sh-n">—</b></span>'
        '<span>EDGES<b id="sh-e">—</b></span>'
        '<span>ORPHANS<b id="sh-o">—</b></span></div></div>'
        '<div class="sh-main">'
        '<div id="sh-rail"></div>'
        '<div class="sh-view">'
        '<div class="sh-pane" id="pane-whole"></div>'
        '<div class="sh-pane" id="pane-graph" hidden></div>'
        '<div class="sh-pane" id="pane-design" hidden></div>'
        '<div class="sh-pane" id="pane-library" hidden></div>'
        "</div></div></div>"
        "<script>window.AMBIT_DATA = " + payload + ";</script>"
        "<script>" + modules_js() + "</script>"
        "<script>" + _init_js.INIT_JS + "</script>"
    )
