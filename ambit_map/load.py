"""The ambit_map artifact loader: reads a scan run's own artifact
files (results/symbols.json, results/edges.json, inventory.json) and
builds a MapModel -- never engine code, never raising.

Imports: only `json`, `pathlib.Path`, and `.model`, per the ambit_map
import boundary (tests/test_import_boundaries.py).
"""
import json
from pathlib import Path

from . import model

_SYMBOLS_REL = "results/symbols.json"
_EDGES_REL = "results/edges.json"
_INVENTORY_REL = "inventory.json"


def _read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _read_fail_reason(exc, rel, tail):
    cls = type(exc).__name__
    if isinstance(exc, FileNotFoundError):
        return f"{cls}: {rel} is missing from this run, {tail}"
    return f"{cls}: {rel} could not be read as JSON, {tail}"


def _damaged(artifact, reason, run_dir):
    return model.DamagedRun(artifact=artifact, reason=reason, run_dir=str(run_dir))


def _grouping(uid, lang, family):
    if isinstance(family, str):
        fam = family.strip()
        if fam and fam.lower() != "unclassified":
            return fam, False
    top = uid.split("/", 1)[0] if "/" in uid else "(root)"
    return f"{lang or '?'}:{top}", True


def _build_symbols(raw):
    if not isinstance(raw, list):
        return ()
    out = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        name = item.get("name")
        if not isinstance(name, str) or not name:
            continue
        out.append(model.SymbolRow(
            name=name,
            kind=item.get("kind") if isinstance(item.get("kind"), str) else "",
            signature=item.get("signature") if isinstance(item.get("signature"), str) else "",
            line=item.get("line") if isinstance(item.get("line"), int) else 0,
            doc=item.get("doc") if isinstance(item.get("doc"), str) else "",
            visibility=item.get("visibility") if isinstance(item.get("visibility"), str) else "",
            truncated=bool(item.get("truncated", False)),
        ))
    return tuple(out)


def _recompute_inbound(known_uids, includes_rows, references_rows, calls_rows):
    inbound = {u: 0 for u in known_uids}
    for e in includes_rows:
        if not isinstance(e, dict):
            continue
        if e.get("resolved"):
            t = e.get("target_file")
            if isinstance(t, str):
                inbound[t] = inbound.get(t, 0) + 1
    for e in references_rows:
        if not isinstance(e, dict):
            continue
        if e.get("resolved"):
            t = e.get("target_file")
            if isinstance(t, str):
                inbound[t] = inbound.get(t, 0) + 1
    for e in calls_rows:
        if not isinstance(e, dict):
            continue
        t = e.get("callee_unit")
        if isinstance(t, str):
            inbound[t] = inbound.get(t, 0) + 1
    return inbound


def _first_mismatch(recomputed, artifact_inbound):
    keys = sorted(set(recomputed) | set(artifact_inbound))
    for k in keys:
        if recomputed.get(k, "absent") != artifact_inbound.get(k, "absent"):
            return k
    return None


def _phantom_for(plane, endpoint_a, endpoint_b, known, line):
    """endpoint_a is the row's own "src"-shaped field (e.g. src_file /
    caller_unit / unit), endpoint_b is the "dst"-shaped field (e.g.
    target_file / callee_unit / table). `known` is the set the two
    endpoints are checked against. Per the model: PhantomEdge.src is
    whichever endpoint IS known (or "" if neither), .dst is the endpoint
    that is NOT known."""
    a_known = endpoint_a in known
    b_known = endpoint_b in known
    if a_known and not b_known:
        return model.PhantomEdge(plane=plane, src=endpoint_a, dst=endpoint_b, line=line)
    if b_known and not a_known:
        return model.PhantomEdge(plane=plane, src=endpoint_b, dst=endpoint_a, line=line)
    return model.PhantomEdge(plane=plane, src="", dst=endpoint_b, line=line)


def load_run(run_dir):
    """Load one scan run directory into a MapModel, or a DamagedRun if
    symbols.json itself is unusable. Never raises."""
    run_dir = Path(run_dir)

    # --- symbols.json --------------------------------------------------------
    symbols_path = run_dir / _SYMBOLS_REL
    try:
        symbols = _read_json(symbols_path)
    except (OSError, ValueError) as exc:
        return _damaged(_SYMBOLS_REL,
                         _read_fail_reason(exc, _SYMBOLS_REL, "so no units can be built."),
                         run_dir)

    if not isinstance(symbols, dict):
        return _damaged(_SYMBOLS_REL,
                         f"TypeError: {_SYMBOLS_REL} is not a JSON object at the top level, "
                         "so no units can be built.",
                         run_dir)

    files = symbols.get("files")
    if not isinstance(files, list):
        return _damaged(_SYMBOLS_REL,
                         f"TypeError: {_SYMBOLS_REL} has no 'files' list, so no units can be built.",
                         run_dir)

    for row in files:
        if not isinstance(row, dict) or not isinstance(row.get("uid"), str) or not row.get("uid"):
            return _damaged(_SYMBOLS_REL,
                             f"ValueError: a file row in {_SYMBOLS_REL} has no usable 'uid', "
                             "so no units can be built.",
                             run_dir)

    seen_uids = set()
    for row in files:
        uid = row["uid"]
        if uid in seen_uids:
            return _damaged(_SYMBOLS_REL,
                             f"ValueError: {_SYMBOLS_REL} lists the same uid more than once, "
                             "so unit identity is not unique.",
                             run_dir)
        seen_uids.add(uid)

    # --- build raw unit rows (final Unit objects assembled further below) ----
    unit_raw = {row["uid"]: row for row in files}
    known_uids = set(unit_raw)
    id_collisions = tuple(sorted(u for u in known_uids if u.startswith(model.TABLE_ID_PREFIX)))

    unresolved_acc = {u: [] for u in known_uids}
    self_acc = {u: [] for u in known_uids}
    table_ops_acc = {u: [] for u in known_uids}
    unknown_sql_acc = {u: [] for u in known_uids}

    includes_acc = {u: [] for u in known_uids}
    included_by_acc = {u: [] for u in known_uids}
    references_acc = {u: [] for u in known_uids}
    referenced_by_acc = {u: [] for u in known_uids}
    calls_acc = {u: [] for u in known_uids}
    called_by_acc = {u: [] for u in known_uids}
    # Data-plane only (emits data, never drives rendering): its
    # own accumulator, kept SEPARATE from includes_acc/included_by_acc so
    # it can never fold into the include plane or the inbound conformance
    # check below (both stay byte-unchanged).
    member_resolved_acc = {u: [] for u in known_uids}
    # The three raw SITE FACTS arrays --
    # same posture as member_resolved_acc above (own accumulator, own
    # fail-closed parse block, never folded into any other plane).
    request_sites_acc = {u: [] for u in known_uids}
    event_sites_acc = {u: [] for u in known_uids}
    component_use_sites_acc = {u: [] for u in known_uids}
    # A fourth array, same posture as the SITE FACTS arrays above.
    import_binding_targets_acc = {u: [] for u in known_uids}

    phantom_edges = []
    tables_map = {}

    # --- edges.json ------------------------------------------------------
    edges_path = run_dir / _EDGES_REL
    edges_obj = None
    edges_damaged = False
    edges_reason = None

    try:
        edges_obj = _read_json(edges_path)
    except (OSError, ValueError) as exc:
        edges_damaged = True
        edges_reason = _read_fail_reason(exc, _EDGES_REL, "so the edge planes are empty.")
        edges_obj = None
    else:
        if not isinstance(edges_obj, dict):
            edges_damaged = True
            edges_reason = (f"TypeError: {_EDGES_REL} is not a JSON object at the top level, "
                             "so the edge planes are empty.")
            edges_obj = None

    # --- plane-shape gate -------------------------------------------------
    if edges_obj is not None and not edges_damaged:
        for key in ("includes", "references", "calls", "tables"):
            val = edges_obj.get(key, [])
            if not isinstance(val, list):
                edges_damaged = True
                edges_reason = (f"TypeError: {_EDGES_REL} has a '{key}' that is not the shape "
                                 "the artifact declares, so the edge planes are empty.")
                break
    if edges_obj is not None and not edges_damaged:
        inbound_val = edges_obj.get("inbound", {})
        if not isinstance(inbound_val, dict):
            edges_damaged = True
            edges_reason = (f"TypeError: {_EDGES_REL} has a 'inbound' that is not the shape "
                             "the artifact declares, so the edge planes are empty.")
    if edges_obj is not None and not edges_damaged:
        ti_val = edges_obj.get("table_index", {})
        if not isinstance(ti_val, dict):
            edges_damaged = True
            edges_reason = (f"TypeError: {_EDGES_REL} has a 'table_index' that is not the shape "
                             "the artifact declares, so the edge planes are empty.")

    # --- config_hash cross-run guard ---------------------------------------
    if edges_obj is not None and not edges_damaged:
        sh = symbols.get("config_hash")
        eh = edges_obj.get("config_hash")
        if isinstance(sh, str) and sh and isinstance(eh, str) and eh and sh != eh:
            edges_damaged = True
            edges_reason = (f"ValueError: {_SYMBOLS_REL} and {_EDGES_REL} carry different "
                             "config_hash values, so they are not from the same scan and the "
                             "edge planes are empty.")

    # --- inbound conformance ------------------------------------------------
    artifact_inbound = {}
    if edges_obj is not None and not edges_damaged:
        includes_rows = edges_obj.get("includes") or []
        references_rows = edges_obj.get("references") or []
        calls_rows = edges_obj.get("calls") or []
        artifact_inbound = edges_obj.get("inbound") or {}
        recomputed = _recompute_inbound(known_uids, includes_rows, references_rows, calls_rows)
        mismatch_uid = _first_mismatch(recomputed, artifact_inbound)
        if mismatch_uid is not None:
            a_val = artifact_inbound.get(mismatch_uid, "absent")
            r_val = recomputed.get(mismatch_uid, "absent")
            edges_damaged = True
            edges_reason = (
                f"ValueError: the edges artifact reports inbound {a_val} for {mismatch_uid} "
                f"but this run's own edge rows add up to {r_val}; a model that disagrees with "
                "its own artifact will not serve edges.")
            artifact_inbound = {}

    # --- adjacency + table plane (only when edges plane is clean) ---------
    # HONEST LIMIT: unit.inbound (assembled below) is carried VERBATIM from the
    # artifact's own 'inbound' field once the conformance check has confirmed it agrees with a
    # naive recompute over includes/references/calls -- the identity in
    # CoverageReport.inversion_contract. The reverse indexes built here
    # (included_by/referenced_by/called_by) are NOT that naive recompute:
    # they additionally divert self-edges to self_refs and edges with an
    # unknown endpoint to phantom_edges, filters the inversion_contract
    # text does not mention. So len(included_by[u]) + len(called_by[u]) +
    # len(referenced_by[u]) can legitimately differ from units[u].inbound
    # whenever u is the target of a quarantined self- or phantom-edge; that
    # is intentional quarantine behavior, not a bug, but a consumer reading
    # inversion_contract as a literal description of THIS model's own
    # indexes will be surprised. See test_map_spine_k1fix.py for pinned
    # reproductions of both cases.
    if edges_obj is not None and not edges_damaged:
        includes_rows = edges_obj.get("includes") or []
        references_rows = edges_obj.get("references") or []
        calls_rows = edges_obj.get("calls") or []
        tables_rows = edges_obj.get("tables") or []
        table_index = edges_obj.get("table_index") or {}

        def _edge_plane(rows, plane, EdgeCls, forward_acc, reverse_acc):
            for row in rows:
                if not isinstance(row, dict):
                    continue
                src = row.get("src_file")
                dst_raw = row.get("target_file")
                # src is an identity field (used as a dict key and in
                # known_uids membership below) so it must be a str or the
                # row is unusable; a non-str dst_raw is still fine for an
                # UNRESOLVED row, where it is only ever carried as
                # UnresolvedRef.raw (coerced to str just below).
                if not isinstance(src, str) or dst_raw is None:
                    continue
                kind = row.get("kind") if isinstance(row.get("kind"), str) else ""
                line = row.get("line") if isinstance(row.get("line"), int) else 0
                if not row.get("resolved"):
                    if src in unresolved_acc:
                        # Machine tokens are interfaces:
                        # "unresolved_reason" is an OPTIONAL
                        # key ambitgraph/edges.py sets on an unresolved
                        # row it can name a SPECIFIC held/refused reason
                        # for -- absent (the row.get default) on every
                        # ORDINARY unresolved row (a target this scan
                        # genuinely never read at all). THE THREE TOKENS
                        # this key actually carries today, this being the
                        # one place any of them is parsed off the wire:
                        # "cross_root_import_held" (a Python absolute
                        # import held on the cross-root tier, OR a Java
                        # import HELD the same way -- java's tier reuses
                        # this SAME token, never a java-named twin);
                        # "wildcard_import" (a Java plain wildcard import
                        # -- `import com.foo.*;` names a package, never a
                        # single file, so it is never even tried against
                        # the resolver); "importer_root_underivable" (a
                        # Java file whose OWN package root could not be
                        # derived -- a default-package file, or one whose
                        # directory does not match its `package`
                        # declaration's suffix -- so none of its imports
                        # is tried against either resolution tier at
                        # all). registry.py's unresolved_reason_sentence
                        # is the dispatch that maps these three literals
                        # to their sentences.
                        reason = row.get("unresolved_reason")
                        unresolved_acc[src].append(
                            model.UnresolvedRef(
                                raw=str(dst_raw), kind=kind, line=line, plane=plane,
                                reason=reason if isinstance(reason, str) else ""))
                    continue
                if not isinstance(dst_raw, str):
                    continue
                if src == dst_raw:
                    if src in self_acc:
                        self_acc[src].append(model.SelfRef(kind=kind, line=line, plane=plane))
                    continue
                if dst_raw not in known_uids or src not in known_uids:
                    phantom_edges.append(_phantom_for(plane, src, dst_raw, known_uids, line))
                    continue
                edge = EdgeCls(src, dst_raw, kind, line)
                forward_acc[src].append(edge)
                reverse_acc[dst_raw].append(edge)

        _edge_plane(includes_rows, "include", model.IncludeEdge, includes_acc, included_by_acc)
        _edge_plane(references_rows, "reference", model.ReferenceEdge, references_acc, referenced_by_acc)

        for row in calls_rows:
            if not isinstance(row, dict):
                continue
            caller = row.get("caller_unit")
            callee = row.get("callee_unit")
            if not isinstance(caller, str) or not isinstance(callee, str):
                continue
            n_sites_raw = row.get("n_sites")
            n_sites = n_sites_raw if isinstance(n_sites_raw, int) and not isinstance(n_sites_raw, bool) else 0
            first_site_raw = row.get("first_site")
            first_site = first_site_raw if isinstance(first_site_raw, int) and not isinstance(first_site_raw, bool) else 0
            via_raw = row.get("via_symbols")
            via = tuple(via_raw) if isinstance(via_raw, list) else ()
            if caller == callee:
                if caller in self_acc:
                    self_acc[caller].append(model.SelfRef(kind="", line=first_site, plane="call"))
                continue
            if caller not in known_uids or callee not in known_uids:
                phantom_edges.append(_phantom_for("call", caller, callee, known_uids, first_site))
                continue
            edge = model.CallEdge(caller, callee, n_sites, first_site, via)
            calls_acc[caller].append(edge)
            called_by_acc[callee].append(edge)

        ops_by_table = {t: [] for t in table_index if isinstance(table_index, dict)}
        for row in tables_rows:
            if not isinstance(row, dict):
                continue
            unit = row.get("unit")
            if not isinstance(unit, str):
                continue
            site_raw = row.get("site")
            site = site_raw if isinstance(site_raw, int) and not isinstance(site_raw, bool) else 0
            if unit not in known_uids:
                phantom_edges.append(model.PhantomEdge(
                    plane="table", src=unit, dst=row.get("table") or "", line=site))
                continue
            op = row.get("op")
            if op == "unknown" or "table" not in row:
                unknown_sql_acc[unit].append(site)
                continue
            table_name = row.get("table")
            if not isinstance(table_name, str) or table_name not in ops_by_table:
                phantom_edges.append(model.PhantomEdge(
                    plane="table", src=unit, dst=table_name or "", line=site))
                continue
            top = model.TableOp(unit=unit, table=table_name,
                                 op=op if isinstance(op, str) else "", site=site)
            table_ops_acc[unit].append(top)
            ops_by_table[table_name].append(top)

        for tname in sorted(table_index):
            info = table_index[tname] if isinstance(table_index[tname], dict) else {}
            owners_raw = info.get("ddl_owners")
            owners = tuple(owners_raw) if isinstance(owners_raw, list) else ()
            for owner in owners:
                if not isinstance(owner, str):
                    continue
                if owner not in known_uids:
                    phantom_edges.append(model.PhantomEdge(plane="table", src="", dst=owner, line=0))
            readers_raw = info.get("readers")
            readers = readers_raw if isinstance(readers_raw, int) and not isinstance(readers_raw, bool) else 0
            writers_raw = info.get("writers")
            writers = writers_raw if isinstance(writers_raw, int) and not isinstance(writers_raw, bool) else 0
            ops = tuple(sorted(ops_by_table.get(tname, []), key=lambda o: (o.unit, o.op, o.site)))
            tables_map[tname] = model.TableNode(
                id=model.TABLE_ID_PREFIX + tname, name=tname,
                ddl_owners=owners, readers=readers, writers=writers, ops=ops)

        # --- member_resolved (data-plane only) -----------------------------
        # FAIL-CLOSED on absence/malformation: an artifact from before this
        # field was added carries no "member_resolved" key at all, and `.get(..., [])`
        # makes that byte-identical to an empty list -- every uid still
        # gets its own empty tuple below, exactly as includes/references/
        # calls already do. A malformed value (present but not a list, or a
        # row missing an identity field) is skipped/ignored, never raised
        # and never a reason to damage the includes/references/calls
        # planes above (already parsed and committed by this point) --
        # this plane's own failure is quarantined to itself.
        member_resolved_rows = edges_obj.get("member_resolved")
        if not isinstance(member_resolved_rows, list):
            member_resolved_rows = []
        for row in member_resolved_rows:
            if not isinstance(row, dict):
                continue
            src = row.get("src_file")
            name = row.get("name")
            through = row.get("through")
            target = row.get("target_file")
            if not (isinstance(src, str) and src and isinstance(name, str) and name
                    and isinstance(through, str) and through
                    and isinstance(target, str) and target):
                continue
            if src not in known_uids:
                continue
            line_raw = row.get("line")
            line = line_raw if isinstance(line_raw, int) and not isinstance(line_raw, bool) else 0
            # Endpoint validation: every OTHER
            # plane routes an edge with an unknown endpoint to
            # phantom_edges (see _edge_plane's own `dst_raw not in
            # known_uids or src not in known_uids` branch above) -- this
            # plane checks `through` and `target_file` as well as `src`, because
            # a stale or hand-made artifact's `through`/`target_file` pointing
            # at a uid this scan never read would otherwise enter the model as
            # an edge to a unit this scan never read. Today's
            # engine only ever emits a "found" chain so this cannot fire
            # from a fresh scan (build_member_resolved's own contract),
            # but a stale edges.json is exactly the case this fail-closed
            # discipline exists to defend against elsewhere in this file.
            if through not in known_uids or target not in known_uids:
                bad = through if through not in known_uids else target
                phantom_edges.append(model.PhantomEdge(
                    plane="member_resolved", src=src, dst=bad, line=line))
                continue
            via_raw = row.get("via")
            via = tuple(v for v in via_raw if isinstance(v, str)) if isinstance(via_raw, list) else ()
            # type_space is FAIL-CLOSED --
            # only a literal `True` counts; absent (an artifact from
            # before this field existed), None, or any other JSON shape all default
            # to False, the same disposition as a genuine value-space
            # trace, never an exception raised on a stale/malformed
            # artifact (this plane's own established quarantine posture).
            type_space = row.get("type_space") is True
            member_resolved_acc[src].append(model.MemberResolvedEdge(
                src=src, name=name, through=through, target=target, via=via,
                line=line, type_space=type_space))

        # --- raw per-file SITE FACTS (request/event/component-use) ---------
        # FAIL-CLOSED on absence/malformation, the SAME posture as
        # member_resolved above: an artifact from before this field existed carries
        # no key at all, `.get(..., [])` makes that byte-identical to an
        # empty list, every uid still gets its own empty tuple. A row with
        # an unknown `src_file` (not in known_uids) or a missing identity
        # field is skipped, never raised, and never damages any other
        # plane already committed by this point.
        def _int_or(v, default=0):
            return v if isinstance(v, int) and not isinstance(v, bool) else default

        def _str_or(v, default=""):
            return v if isinstance(v, str) else default

        request_sites_rows = edges_obj.get("request_sites")
        if not isinstance(request_sites_rows, list):
            request_sites_rows = []
        for row in request_sites_rows:
            if not isinstance(row, dict):
                continue
            src = row.get("src_file")
            path = row.get("path")
            if not (isinstance(src, str) and src and isinstance(path, str)):
                continue
            if src not in known_uids:
                continue
            request_sites_acc[src].append(model.RequestSite(
                src=src, path=path, line=_int_or(row.get("line")),
                method_hint=_str_or(row.get("method_hint")),
                is_external=bool(row.get("is_external", False))))

        event_sites_rows = edges_obj.get("event_sites")
        if not isinstance(event_sites_rows, list):
            event_sites_rows = []
        for row in event_sites_rows:
            if not isinstance(row, dict):
                continue
            src = row.get("src_file")
            role = row.get("role")
            system = row.get("system")
            channel = row.get("channel")
            if not (isinstance(src, str) and src and role in ("emit", "listen")
                    and isinstance(system, str) and system
                    and isinstance(channel, str) and channel):
                continue
            if src not in known_uids:
                continue
            event_sites_acc[src].append(model.EventSite(
                src=src, role=role, system=system, channel=channel,
                line=_int_or(row.get("line"))))

        component_use_sites_rows = edges_obj.get("component_use_sites")
        if not isinstance(component_use_sites_rows, list):
            component_use_sites_rows = []
        for row in component_use_sites_rows:
            if not isinstance(row, dict):
                continue
            src = row.get("src_file")
            tag = row.get("tag")
            if not (isinstance(src, str) and src and isinstance(tag, str) and tag):
                continue
            if src not in known_uids:
                continue
            component_use_sites_acc[src].append(model.ComponentUseSite(
                src=src, tag=tag, line=_int_or(row.get("line"))))

        # A fourth SAME-shape array -- an artifact written before this
        # field existed carries no "import_binding_targets" key at all, and
        # `.get(..., [])` below leaves every unit's own tuple empty,
        # exactly the member_resolved/request_sites precedent already
        # established.
        import_binding_targets_rows = edges_obj.get("import_binding_targets")
        if not isinstance(import_binding_targets_rows, list):
            import_binding_targets_rows = []
        for row in import_binding_targets_rows:
            if not isinstance(row, dict):
                continue
            src = row.get("src_file")
            name = row.get("name")
            target = row.get("target_file")
            if not (isinstance(src, str) and src and isinstance(name, str) and name
                   and isinstance(target, str) and target):
                continue
            if src not in known_uids or target not in known_uids:
                continue
            import_binding_targets_acc[src].append(model.ImportBindingTarget(
                src=src, name=name, target=target, line=_int_or(row.get("line"))))

    # --- inventory.json (never damages units or edges) ----------------
    inventory_path = run_dir / _INVENTORY_REL
    inventory_skipped = {}
    inventory_skipped_detail = {}
    bounds_state = "absent"
    bounds_reason = None
    bounds = None

    try:
        inv = _read_json(inventory_path)
    except (OSError, ValueError) as exc:
        if isinstance(exc, FileNotFoundError):
            bounds_reason = ("FileNotFoundError: this run has no inventory.json, so its "
                              "coverage bounds are unknown.")
        else:
            bounds_reason = (f"{type(exc).__name__}: this run's inventory.json could not be "
                              "read, so its coverage bounds are unknown.")
    else:
        if not isinstance(inv, dict):
            bounds_reason = ("TypeError: this run's inventory.json is not a JSON object at the "
                              "top level, so its coverage bounds are unknown.")
        else:
            if isinstance(inv.get("skipped"), dict):
                inventory_skipped = inv["skipped"]
            # The PATHS beside the counts. Validated per reason rather than
            # wholesale: a block of the wrong shape is dropped and the rest
            # kept, because half a usable answer beats none -- but a value
            # that is not a list of strings is never handed on half-parsed,
            # since the reader downstream cannot tell a malformed entry from
            # an empty folder and would print the difference as a fact.
            detail = inv.get("skipped_detail")
            if isinstance(detail, dict):
                for _reason, _paths in detail.items():
                    if isinstance(_paths, list) and all(
                            isinstance(path, str) for path in _paths):
                        inventory_skipped_detail[_reason] = list(_paths)
            if "coverage_bounds" not in inv:
                bounds_state = "predates-declaration"
                bounds_reason = ("the scan did not record coverage bounds -- it predates "
                                  "declaration; exclusions unknown.")
            else:
                cb = inv["coverage_bounds"]
                if isinstance(cb, dict) and cb.get("declared") is False:
                    bounds_state = "predates-declaration"
                    note = cb.get("note")
                    bounds_reason = note if isinstance(note, str) and note else (
                        "the scan did not record coverage bounds -- it predates declaration; "
                        "exclusions unknown.")
                elif isinstance(cb, dict) and isinstance(cb.get("bounds"), list):
                    bounds_state = "declared"
                    bounds = cb
                    bounds_reason = None
                else:
                    bounds_reason = ("TypeError: this run's inventory.json has a coverage_bounds "
                                      "block in an unrecognised shape, so its coverage bounds "
                                      "are unknown.")

    # --- assemble final Unit objects + CoverageReport + MapModel ------------
    units = {}
    for uid in sorted(unit_raw):
        row = unit_raw[uid]
        lang = row.get("lang") if isinstance(row.get("lang"), str) else ""
        family = row.get("family")
        grouping_key, grouping_derived = _grouping(uid, lang, family)
        inbound_raw = artifact_inbound.get(uid, 0)
        inbound_val = inbound_raw if isinstance(inbound_raw, int) and not isinstance(inbound_raw, bool) else 0
        bytes_raw = row.get("bytes")
        bytes_val = bytes_raw if isinstance(bytes_raw, int) and not isinstance(bytes_raw, bool) else 0
        lines_raw = row.get("lines")
        lines_val = lines_raw if isinstance(lines_raw, int) and not isinstance(lines_raw, bool) else 0
        units[uid] = model.Unit(
            id=uid, uid=uid,
            sha1=row.get("sha1") if isinstance(row.get("sha1"), str) else "",
            bytes=bytes_val,
            lines=lines_val,
            lang=lang,
            family=family if (family is None or isinstance(family, str)) else None,
            group=row.get("group") if isinstance(row.get("group"), str) else "",
            desc=row.get("desc") if isinstance(row.get("desc"), str) else "",
            prefix=row.get("prefix") if isinstance(row.get("prefix"), str) else "",
            access_gate=row.get("access_gate") if isinstance(row.get("access_gate"), str) else "",
            route=row.get("route") if isinstance(row.get("route"), str) else None,
            routedness=row.get("routedness") if isinstance(row.get("routedness"), str) else "",
            symbols=_build_symbols(row.get("symbols")),
            grouping_key=grouping_key,
            grouping_derived=grouping_derived,
            unresolved_refs=tuple(sorted(unresolved_acc[uid],
                                          key=lambda r: (r.plane, r.line, r.raw))),
            self_refs=tuple(sorted(self_acc[uid], key=lambda r: (r.plane, r.line, r.kind))),
            table_ops=tuple(sorted(table_ops_acc[uid], key=lambda t: (t.table, t.op, t.site))),
            unknown_sql_sites=tuple(sorted(unknown_sql_acc[uid])),
            inbound=inbound_val,
        )

    # NOTE: iterate sorted(known_uids), never the bare set -- a dict
    # comprehension seeded from a set iterates in PYTHONHASHSEED order for
    # str keys, byte-identical only by coincidence within one process (the
    # same failure ambitgraph/edges.py already guards against).
    includes = {u: tuple(sorted(includes_acc[u], key=lambda e: (e.dst, e.kind, e.line)))
                for u in sorted(known_uids)}
    included_by = {u: tuple(sorted(included_by_acc[u], key=lambda e: (e.src, e.kind, e.line)))
                   for u in sorted(known_uids)}
    references = {u: tuple(sorted(references_acc[u], key=lambda e: (e.dst, e.kind, e.line)))
                  for u in sorted(known_uids)}
    referenced_by = {u: tuple(sorted(referenced_by_acc[u], key=lambda e: (e.src, e.kind, e.line)))
                     for u in sorted(known_uids)}
    calls = {u: tuple(sorted(calls_acc[u], key=lambda e: (-e.n_sites, e.callee)))
             for u in sorted(known_uids)}
    called_by = {u: tuple(sorted(called_by_acc[u], key=lambda e: (-e.n_sites, e.caller)))
                 for u in sorted(known_uids)}
    member_resolved = {u: tuple(sorted(member_resolved_acc[u], key=lambda e: (e.line, e.name)))
                       for u in sorted(known_uids)}
    request_sites = {u: tuple(sorted(request_sites_acc[u], key=lambda s: (s.line, s.path)))
                     for u in sorted(known_uids)}
    event_sites = {u: tuple(sorted(event_sites_acc[u], key=lambda s: (s.line, s.channel)))
                  for u in sorted(known_uids)}
    component_use_sites = {u: tuple(sorted(component_use_sites_acc[u], key=lambda s: (s.line, s.tag)))
                           for u in sorted(known_uids)}
    import_binding_targets = {
        u: tuple(sorted(import_binding_targets_acc[u], key=lambda e: (e.line, e.name)))
        for u in sorted(known_uids)}

    symbols_coverage = symbols.get("coverage") if isinstance(symbols.get("coverage"), dict) else {}
    symbols_totals = symbols.get("totals") if isinstance(symbols.get("totals"), dict) else {}
    symbols_instrument = symbols.get("instrument") if isinstance(symbols.get("instrument"), dict) else {}
    symbols_engine = symbols.get("engine") if isinstance(symbols.get("engine"), str) else ""
    # The engine's fingerprint stamp -- a 64-hex digest string, or absent
    # (a run recorded before this stamp existed) / explicitly null (the
    # engine could not compute one).
    # Both "never read" and "read as None" collapse to the same fallback
    # value here, which is exactly what the _absent flag exists to tell
    # apart: it is True whenever the KEY reads as anything but a real hex
    # string, present or not.
    symbols_engine_fingerprint = (
        symbols.get("engine_fingerprint")
        if isinstance(symbols.get("engine_fingerprint"), str) else None)
    symbols_engine_fingerprint_absent = not isinstance(
        symbols.get("engine_fingerprint"), str)
    symbols_config_hash = symbols.get("config_hash") if isinstance(symbols.get("config_hash"), str) else ""
    symbols_stale = symbols.get("stale_after_hours") if isinstance(symbols.get("stale_after_hours"), int) else None
    symbols_generated_at = symbols.get("generated_at") if isinstance(symbols.get("generated_at"), str) else ""

    if edges_obj is not None:
        edges_coverage = edges_obj.get("coverage") if isinstance(edges_obj.get("coverage"), dict) else None
        edges_totals = edges_obj.get("totals") if isinstance(edges_obj.get("totals"), dict) else None
        edges_instrument = edges_obj.get("instrument") if isinstance(edges_obj.get("instrument"), dict) else None
        edges_engine = edges_obj.get("engine") if isinstance(edges_obj.get("engine"), str) else None
        edges_config_hash = edges_obj.get("config_hash") if isinstance(edges_obj.get("config_hash"), str) else None
        edges_stale = edges_obj.get("stale_after_hours") if isinstance(edges_obj.get("stale_after_hours"), int) else None
        edges_generated_at = edges_obj.get("generated_at") if isinstance(edges_obj.get("generated_at"), str) else None
        caps = edges_obj.get("caps") if isinstance(edges_obj.get("caps"), dict) else None
        inversion_contract = edges_obj.get("inversion_contract") if isinstance(edges_obj.get("inversion_contract"), str) else None
        ec = edges_coverage or {}
        ambiguous_names = ec.get("ambiguous_names") if isinstance(ec.get("ambiguous_names"), int) else None
        ambiguous_sample_raw = ec.get("ambiguous_sample")
        ambiguous_sample = tuple(ambiguous_sample_raw) if isinstance(ambiguous_sample_raw, list) else ()
        unvalidated_names = ec.get("unvalidated_names") if isinstance(ec.get("unvalidated_names"), int) else None
    else:
        edges_coverage = None
        edges_totals = None
        edges_instrument = None
        edges_engine = None
        edges_config_hash = None
        edges_stale = None
        edges_generated_at = None
        caps = None
        inversion_contract = None
        ambiguous_names = None
        ambiguous_sample = ()
        unvalidated_names = None

    coverage = model.CoverageReport(
        symbols_generated_at=symbols_generated_at,
        edges_generated_at=edges_generated_at,
        symbols_coverage=symbols_coverage,
        edges_coverage=edges_coverage,
        symbols_totals=symbols_totals,
        edges_totals=edges_totals,
        symbols_instrument=symbols_instrument,
        edges_instrument=edges_instrument,
        symbols_engine=symbols_engine,
        symbols_engine_fingerprint=symbols_engine_fingerprint,
        symbols_engine_fingerprint_absent=symbols_engine_fingerprint_absent,
        edges_engine=edges_engine,
        symbols_config_hash=symbols_config_hash,
        edges_config_hash=edges_config_hash,
        symbols_stale_after_hours=symbols_stale,
        edges_stale_after_hours=edges_stale,
        caps=caps,
        inversion_contract=inversion_contract,
        ambiguous_names=ambiguous_names,
        ambiguous_sample=ambiguous_sample,
        unvalidated_names=unvalidated_names,
        bounds_state=bounds_state,
        bounds_reason=bounds_reason,
        bounds=bounds,
        inventory_skipped=inventory_skipped,
        inventory_skipped_detail=inventory_skipped_detail,
    )

    derived_grouping = any(u.grouping_derived for u in units.values())

    return model.MapModel(
        run_dir=str(run_dir),
        units=units,
        tables=tables_map,
        includes=includes,
        included_by=included_by,
        references=references,
        referenced_by=referenced_by,
        calls=calls,
        called_by=called_by,
        coverage=coverage,
        derived_grouping=derived_grouping,
        edges_damaged=edges_damaged,
        edges_reason=edges_reason,
        phantom_edges=tuple(phantom_edges),
        id_collisions=id_collisions,
        member_resolved=member_resolved,
        request_sites=request_sites,
        event_sites=event_sites,
        component_use_sites=component_use_sites,
        import_binding_targets=import_binding_targets,
    )
