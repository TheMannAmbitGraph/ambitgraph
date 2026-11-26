"""ambitgraph.responsibility -- the responsibility overlay: the
record inside a scanned repository, turned into overlay data keyed by
the map's unit ids. The scan emits it as a run artifact; the UrCode
screen's responsibilities toggle reads that artifact, never this module
and never the record.

One direction only: the record FILE in, a plain dict out. This module
parses `.ambit/responsibility.jsonl` itself, standard library only -- the
file format is the contract with the record library that writes it, never
an import of it. Its resolution rules are a deliberate mirror of the record
library's; the lockstep test in tests/test_responsibility_overlay.py compares
both implementations on shared fixtures so they cannot drift apart
silently.

Absence is not an alarm: a repository with no record yields an empty
overlay and the map renders exactly as it does with no record. A torn record
yields only a damaged marker under "__damaged__", never a crash and never
rows -- a half-read record could mis-assign, so a damaged file assigns
nothing and says why.

A node ending with "/" is a folder node; any other node is a file node.
A file's own exact record does not replace the nearest covering folder's
record -- it ADDS to it: the unit's rows carry its own on-records first,
then the nearest covering folder's on-records. A sub-folder's own claim
is itself a folder node, so it carves its subtree out of any outer
folder's reach; turning a file's exact chain off closes only that
chain's row, leaving the folder's rows untouched. A folder unit query is
unaffected: the longest matching folder prefix still wins alone."""

from __future__ import annotations

import datetime as _dt
import json
from pathlib import Path

RESPONSIBILITY_RELPATH = ".ambit/responsibility.jsonl"


def _parse_ts(value):
    """Return `value` parsed as an ISO-8601 timestamp, the "Z" suffix read as UTC.

    @param value: an ISO-8601 timestamp, or any value coercible via str() (str or object)
    @return: the parsed timestamp (datetime.datetime)
    @raises ValueError: when the value cannot be parsed as ISO-8601
    """
    return _dt.datetime.fromisoformat(str(value).replace("Z", "+00:00"))   # Z read as UTC before parsing


def _read_raw(path):
    """Return every parsed record, and why the file is damaged if it is.
    Logic: reads the file line by line; the first line that is not JSON, not
    a responsibility record's shape, or carries an unusable or naive
    "expires" ends trust in the WHOLE file, reported rather than skipped.

    @param path: the record file's path, as load_ownership resolves it (Path)
    @return: (records, damaged_reason) — records in file order; damaged_reason
             is None unless a line broke trust, in which case records is
             incomplete and it names which line and why (tuple of list and
             str or None)
    """
    records = []
    # lineno starts at 1 and the text is cut at "\n" alone -- read_text has already
    # folded CR LF and a lone CR into it -- so a reported line number matches a text editor's
    for lineno, line in enumerate(
            path.read_text(encoding="utf-8").split("\n"), start=1):   # file's lines, UTF-8 decoded
        if not line.strip():
            continue
        try:
            raw = json.loads(line)
        except ValueError:
            return records, "line {0} is not JSON".format(lineno)
        # Shape checks for every field the resolver later touches: node a
        # string, chain a list of strings, state one of the two words,
        # why a string when present.
        if not isinstance(raw, dict) or not isinstance(raw.get("node"), str) \
                or not isinstance(raw.get("chain"), list) \
                or not all(isinstance(h, str) for h in raw.get("chain", [])) \
                or raw.get("state") not in ("on", "off") \
                or not isinstance(raw.get("why", ""), str):
            return records, "line {0} is not a responsibility record".format(lineno)
        # An expires the resolver could not compare against `now` must be
        # refused HERE -- the fail-soft promise means no raise later.
        expires = raw.get("expires")
        if expires is not None:
            try:
                parsed = _parse_ts(expires)
            except (ValueError, TypeError):
                return records, "line {0} carries an unusable expires".format(lineno)
            if parsed.tzinfo is None:
                return records, "line {0} carries a naive expires".format(lineno)
        records.append(raw)
    return records, None


def _covers(rec_node: str, unit: str) -> bool:
    """Return whether `rec_node` covers `unit`, exactly or by subtree.

    @param rec_node: a responsibility record's node (str)
    @param unit: the unit id being queried (str)
    @return: True when the node names `unit` exactly, or is a folder node
             ("/"-suffixed) that is a prefix of it (bool)
    """
    # a folder node ("/"-suffixed) covers everything under it, not just itself
    return rec_node == unit or (rec_node.endswith("/")
                                and unit.startswith(rec_node))


def _row_for(rec, now):
    """Return one record's overlay row: the deepest chain element still
    live against `now`.
    Logic: walks the chain root-first, stopping before the acting (last)
    holder if its expiry has passed, so the result is the deepest holder
    that survives.

    @param rec: one standing responsibility record, chain required (dict)
    @param now: the instant on-records are compared against (datetime.datetime)
    @return: {"holder", "chain", "why", "via", "guest", "expires"} — holder
             is the deepest surviving chain element, or None when the whole
             walk broke before adding one (dict)
    """
    # the record's chain arrives as a plain JSON list; make it a tuple so
    # every row's chain is the same immutable shape the record library uses
    chain = tuple(rec["chain"])
    expires = rec.get("expires")
    # Walk root-first; the expiry applies to the acting holder alone, so a
    # passed expiry ends the walk before the last element and the answer
    # rolls up the surviving prefix.
    live = []
    for position, holder in enumerate(chain):   # walk the chain root-first, tracking each holder's position
        # only the chain's last element is the acting holder -- an expiry
        # never applies to a delegator further up the chain
        acting = position == len(chain) - 1
        if acting and expires is not None \
                and now >= _parse_ts(expires):
            break
        live.append(holder)
    # the row this record answers with: the deepest surviving holder (None
    # when the whole walk broke before adding one), the full chain, the
    # reason, the node that covered the query, and the guest-term fields
    return {
        "holder": live[-1] if live else None,
        "chain": chain,
        "why": rec.get("why", ""),
        "via": rec["node"],
        "guest": expires is not None,
        "expires": expires,
    }


def load_ownership(repo_root, unit_ids, *, now) -> dict:
    """Return the resolved owner rows for every unit the responsibility
    record covers.
    Logic: reduces the file to its latest record per (node, exact chain),
    then resolves each unit against that standing set -- a folder unit by
    the longest covering node, a file unit by its own exact records plus
    the nearest covering folder's.

    @param repo_root: the scanned repository's root (Path or str)
    @param unit_ids: every unit id to resolve; a folder id ends with "/" (iterable of str)
    @param now: the instant a record's expiry is compared against; this
             function reads no clock of its own (datetime.datetime)
    @return: {unit_id: (owner_row, ...)} for every unit the record reaches;
             a unit the record does not cover is absent, never present with
             an empty tuple. An owner row is {"holder", "chain", "why",
             "via", "guest", "expires"} -- holder is the deepest live chain
             element (None when no chain element survives), via is the
             record node that covered the unit (a folder when inherited),
             and the tuple holds one row per standing on-record, never
             deduplicated by holder. {"__damaged__": reason} is returned
             instead when a line of the record file breaks trust (dict)
    """
    path = Path(repo_root) / RESPONSIBILITY_RELPATH
    if not path.exists():
        return {}
    raw_records, damaged = _read_raw(path)   # records so far, and a damage reason if one line broke trust
    if damaged:
        return {"__damaged__": damaged}
    # Latest line wins per (node, exact chain): dict overwrite in file
    # order is that reduction, because a writer can only append.
    standing = {}
    for rec in raw_records:   # rec: one responsibility record
        standing[(rec["node"], tuple(rec["chain"]))] = rec   # keyed by (node, exact chain); last line wins
    overlay = {}
    for unit in unit_ids:
        if unit.endswith("/"):
            # Folder query: the longest covering node wins alone, whatever
            # its depth.
            matches = [rec for rec in standing.values()
                       if _covers(rec["node"], unit)]   # keep only records whose node covers this unit
            if not matches:
                continue
            winning = max(len(rec["node"]) for rec in matches)   # longest match's length
            # only the winning-length match(es) that are "on" produce a row
            rows = [_row_for(rec, now) for rec in matches
                    if len(rec["node"]) == winning and rec["state"] == "on"]
        else:
            # File query: every record standing at the exact node...
            exact = [rec for rec in standing.values() if rec["node"] == unit]
            # ...plus every folder node that covers this file, ON OR OFF --
            # an off record must still be counted here, or a nearer folder
            # that is off would stop masking the outer folder and an outer
            # on-record would wrongly reach past the nearer one
            folders = [rec for rec in standing.values()
                       if rec["node"].endswith("/")
                       and _covers(rec["node"], unit)]
            # the exact rows resolve first, in their own standing order,
            # on-only
            rows = [_row_for(rec, now) for rec in exact
                    if rec["state"] == "on"]
            if folders:
                # only the longest (nearest) covering folder node is
                # consulted -- an outer folder never reaches past a nearer
                # one
                nearest = max(len(rec["node"]) for rec in folders)
                rows.extend(_row_for(rec, now) for rec in folders
                            if len(rec["node"]) == nearest   # only the nearest covering depth
                            and rec["state"] == "on")   # and only the ones currently on
        if rows:
            overlay[unit] = tuple(rows)   # store this unit's resolved rows
    return overlay
