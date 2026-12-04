/* InsideView — one Library file, opened as a graph of what it
   defines: module-level code, function and method chips, object
   and record cards, and the edges the scan resolved among them,
   walled by the file's own inbound and outbound ports.

   THE ONE SECRET IT HIDES: how a file's own definitions, shapes
   and object rows (already on the payload) become one laid-out
   drawing -- box sizes, edge routing, which edges are local and
   which cross a wall, and the wall grading that names a caller's
   or a callee's own function.

   Hand-built SVG, the idiom graph.js and charts.js use: one
   coordinate system computed from text-width estimates, never from
   a live DOM measurement, so the drawing needs no geometry read off
   a hidden pane. The svg's width and height are its drawing's own
   size; the stylesheet shrinks it to its column and never past it,
   so the whole drawing is always in frame.

   EVERY CARD IS ObjectCard's. The layout sizes a card with
   ObjectCard.measure or ObjectCard.memberless before placing it,
   then ObjectCard.draw draws it where the layout put it, with this
   view's classes and attributes handed in.

   TEXT FIT. textW, fit, charAdvance and wrapRows are graph.js's
   module-scope functions, never declared again here; graph.js and
   objectcard.js are both served before this module (see
   __init__.py's _MODULES).

   PUBLIC SURFACE:
     new InsideView(data)
     .render(node, nodeIndex, state) -> the pane's markup for one file
     .floorModel(node, nodeIndex) -> {nodes, edges, undrawn, stubs}, one
       file's functions, the calls between them, the recorded in-file calls
       no line stands for (with the calls to a name defined more than once),
       and the calls that leave the file, for the whole map's function
       floor */
"use strict";

class InsideView {
  /* Binds one InsideView to the page's whole payload, reading the callable
   * kinds once into a Set so every render looks a row's kind up by
   * membership.
   * @param data: the page's whole payload (object)
   */
  constructor(data) {
    this.data = data;
    this._callable = new Set((data.kinds && data.kinds.callable) || []);
  }

  /* Render one file's Inside drawing.
   * Logic: builds the node model and this state's edges, lays out the
   *   every-connection edge set once, then joins the notes, toolbar, SVG,
   *   wall notes and footer.
   * @param node: the file's own payload node (object)
   * @param nodeIndex: this file's index into data.nodes (number)
   * @param state: {focus: id string or null, showAll: bool} (object)
   * @return: the pane's markup for this file's Inside view (string)
   */
  render(node, nodeIndex, state) {
    const esc = escMarkup;
    const focus = (state && state.focus) || null;
    const showAll = !!(state && state.showAll);
    const hasShapes = "shapes" in node;
    const hasObjects = "objects" in node;
    // the honesty lines an empty or non-Python file needs above the drawing
    let pre = "";
    if (!node.fns.length && !node.others.length) {
      pre += '<div class="iv-note">This file defines nothing the scan reads.</div>';
    }
    if (!hasShapes) {
      const ext = (node.id.split(".").pop() || "").toLowerCase();
      // what IS drawn follows the file's own data: a file with object rows
      // shows what they are made of, so the sentence names it rather than
      // denying it
      pre += '<div class="iv-note">Function-level calls are not traced for ' +
        "." + esc(ext) + " files in this run, so no within-file edges " +
        ((node.objects || []).length
          ? "are drawn below — only the definitions this scan read, what its " +
            "objects are made of, and the other scanned files that call into it " +
            "or that it calls.</div>"
          : "or class structure are drawn below — only the definitions this " +
            "scan read and the other scanned files that call into it or that it " +
            "calls.</div>");
    }
    const model = this._buildModel(node, nodeIndex, hasShapes, hasObjects);
    // local calls, inheritance and composition always; name-matched and
    // wall edges only under a pin or every connection
    const edges = this._edges(model, focus, showAll);
    // the layout routes the every-connection edge set whatever this state
    // draws: every state's edges are a subset of it, so pinning a node or
    // drawing every connection never moves a box or an edge's lane
    const layout = this._layout(model, this._edges(model, null, true).visible);
    const svg = '<div class="iv-canvas-wrap">' + this._draw(model, layout, edges, focus) + "</div>";
    const toggle = '<div class="iv-toolbar">' +
      '<span class="iv-chip' + (showAll ? " iv-on" : "") + '" data-lb="ivshowall|" ' +
      'role="button" tabindex="0">Show every connection</span>' +
      (focus ? '<span class="iv-chip" data-lb="ivclear|" role="button" ' +
        'tabindex="0">✕ Clear focus</span>' : "") + "</div>";
    // the "no call recorded" sentences live in HTML, not the SVG: a wall
    // column is only ~180px wide and these sentences run well past that, and
    // an SVG <text> element cannot wrap on its own, so plain block text,
    // which wraps itself, carries them below the drawing
    let wallNote = "";
    if (!this._portGroups(model, "left").length) {
      wallNote += '<div class="iv-note">No call from another scanned file ' +
        "into this one was recorded.</div>";
    }
    if (!this._portGroups(model, "right").length) {
      // the file's OWN lane limits, already filtered to its own language by
      // the engine (`node.lane_note`) -- never recomposed from the run's
      // whole `call_limits` list, whose rows span every lane the run traced
      // and would print another language's sentence on this file's page
      const limits = node.lane_note;
      wallNote += '<div class="iv-note">No call from this file into ' +
        "another scanned file was recorded." +
        (limits ? " " + esc(limits) : "") + "</div>";
    }
    const footer = this._footer(edges, showAll);
    return pre + toggle + svg + wallNote + footer;
  }

  /* ---- model: every node this file's page can draw, by its own id ---- */

  /* Build this file's drawable nodes -- the module bucket, function and
   * method chips, object and record cards, and a chip for every other
   * definition -- each keyed by a stable id that edges and layout refer to.
   * Logic: every definition row becomes one node, and one that is not
   *   callable takes the object row matching its name and line. An object
   *   row left over then joins the one definition of its name still without
   *   a row, when exactly one such definition and one such row exist: the
   *   symbol plane and the object plane can place one object on different
   *   lines, and it still draws as one card with its members. A record, or
   *   a row no definition takes, becomes a node of its own. `objId` maps
   *   every object row to the node it draws in -- the one map edge ends and
   *   base grouping read.
   * @param node: the file's own payload node (object)
   * @param nodeIndex: this file's index into data.nodes (number)
   * @param hasShapes: whether the payload traced calls for this file (bool)
   * @param hasObjects: whether the scan reads object rows for this file's
   *   language (bool)
   * @return: {node, nodeIndex, byId, order, byName, objId, hasShapes,
   *   hasObjects} (object)
   */
  _buildModel(node, nodeIndex, hasShapes, hasObjects) {
    const byId = new Map(), order = [], objId = new Map();
    // one node in drawing order; an id already taken is told apart by the
    // node's name, then by its position
    const add = entry => {
      if (byId.has(entry.id)) entry.id += ":" + entry.name;
      if (byId.has(entry.id)) entry.id += ":" + order.length;
      byId.set(entry.id, entry);
      order.push(entry.id);
      if (entry.objRow) objId.set(entry.objRow, entry.id);
    };
    add({ id: "mod", kind: "module", name: "module-level code", row: null, objRow: null });
    // the definitions no object row matched by name and line
    const waiting = [];
    (node.fns || []).forEach(row => {
      if (this._callable.has(row.kind)) {
        add({ id: "fn:" + row.line, kind: "fn", name: row.name, row, objRow: null });
        return;
      }
      const entry = { id: "cls:" + row.line, kind: "cls", name: row.name, row,
        objRow: hasObjects ? ObjectCard.rowFor(node, row) : null };
      add(entry);
      if (!entry.objRow) waiting.push(entry);
    });
    const objects = hasObjects ? node.objects || [] : [];
    const unjoined = objects.filter(objRow => objRow.kind !== "record" && !objId.has(objRow));
    // how many entries of a list carry this name
    const named = (list, name) => list.filter(item => item.name === name).length;
    objects.forEach(objRow => {
      if (objId.has(objRow)) return;
      if (objRow.kind === "record") {
        add({ id: "rec:" + objRow.def_line, kind: "rec", name: objRow.name, row: null, objRow });
        return;
      }
      if (named(waiting, objRow.name) === 1 && named(unjoined, objRow.name) === 1) {
        const entry = waiting.find(item => item.name === objRow.name);
        entry.objRow = objRow;
        objId.set(objRow, entry.id);
        return;
      }
      // the object plane read a class the symbol plane never listed as a
      // definition: still drawn, from the object row alone
      add({ id: "cls:" + objRow.def_line, kind: "cls", name: objRow.name, row: null, objRow });
    });
    // everything else the file defines -- the List's "Also defined here"
    // rows, such as a table or an index -- each drawn as a chip of its own
    (node.others || []).forEach(row => {
      add({ id: "def:" + row.line, kind: "def", name: row.name, row, objRow: null });
    });
    // every name a same-file call could name, so a shape's `calls` entry can
    // be matched back to the node that owns it; an "Also defined here" row is
    // never a call's target, so it never makes a called name ambiguous.
    // A Map, never a plain object: a definition can be named "constructor"
    // or "toString", which Object.prototype already defines, so a plain
    // object's lookup would read an inherited function where this code
    // expects an array to push onto.
    const byName = new Map();
    order.forEach(id => {
      const entry = byId.get(id);
      if (entry.kind === "def") return;
      if (!byName.has(entry.name)) byName.set(entry.name, []);
      byName.get(entry.name).push(id);
    });
    return { node, nodeIndex, byId, order, byName, objId, hasShapes, hasObjects };
  }

  /* The node a resolved base draws in, or undefined when it is not drawn here.
   * Logic: a base resolved into this same file names its class by the name
   *   and line the object plane recorded, so it is found among the file's
   *   own object rows by both, then through `objId` to the node that row
   *   draws in.
   * @param model: this file's built node model (object)
   * @param base: one bases_resolved entry, {name, unit, def_line} (object)
   * @return: the base's node id, or undefined (string or undefined)
   */
  _baseId(model, base) {
    if (base.unit !== model.node.id) return undefined;
    const row = (model.node.objects || []).find(objRow => objRow.kind !== "record" &&
      objRow.name === base.name && objRow.def_line === base.def_line);
    return row ? model.objId.get(row) : undefined;
  }

  /* The node a held class draws in, or undefined when this file declares no
   * class of that name, or more than one -- a held class is recorded by its
   * name alone, so a name two classes share names neither.
   * @param model: this file's built node model (object)
   * @param held: one holds entry, {field, class, unit} (object)
   * @return: the held class's node id, or undefined (string or undefined)
   */
  _heldId(model, held) {
    if (held.unit !== model.node.id) return undefined;
    const rows = (model.node.objects || []).filter(objRow => objRow.kind !== "record" &&
      objRow.name === held.class);
    return rows.length === 1 ? model.objId.get(rows[0]) : undefined;
  }

  /* ---- layout: one pass, text-width estimates only ---- */

  /* Lay out the whole drawing and route every edge it can ever draw.
   * Logic: stacks both wall columns, sizes the two gutters, lays out the
   *   content rows, pins each edge end, places rows with their channel
   *   lanes, then assigns gutter lanes and builds each orthogonal path; then
   *   lays it out again with the rows below a side's wall and gutter lanes
   *   spread across that side, kept only when it still clears them.
   * @param model: this file's built node model, from `_buildModel` (object)
   * @param universe: every edge any state of this file can draw -- the
   *   every-connection set, of which each state's own edges are a subset (array)
   * @return: {boxes, cols, routes, width, height} -- `boxes` maps a content
   *   node id to its {x, y, w, h} (and a card's sized `card`); `cols` holds
   *   each wall's laid-out labels and ports; `routes` maps `_edgeKey(edge)`
   *   to its path data (object)
   */
  _layout(model, universe) {
    // Five vertical bands, left to right: inbound wall (caller ports), left
    // gutter, content column, right gutter, outbound wall (callee ports).
    // The content column stacks rows -- module bucket, wrapped function-chip
    // rows, cards in grid rows -- with a CHANNEL between rows that no box or
    // text occupies. Every edge owns its geometry, so no two edges share a
    // line: its own PIN on each end's border, its own LANE in the channel
    // above each content end, and its own LANE in a gutter when its ends sit
    // in different rows. A path reads: up from the source pin into its
    // channel lane, along to its gutter lane, along the gutter to the
    // target's channel lane, along to the target pin, down onto it.
    // TARGET: the width the file page's main column offers (.lb-main's
    // max-width in next_embed.css), so a drawing whose walls and gutters fit
    // draws at one user unit per CSS pixel; CMIN: the content column's floor
    const PAD = 12, WALL = 164, TARGET = 640, CMIN = 260;
    // LANE: the distance between two parallel lanes -- 5, or wider when a
    // wall edge's stroke is heavy enough that two such strokes 5 apart
    // would leave under one unit of clear space between their inks;
    // GUT_MARGIN: a gutter's clear border on each side; CLEAR: the lowest
    // channel lane's height above its row, room for an arrowhead;
    // TOP_CLEAR: the highest lane's distance below the row above; RUN_GAP:
    // the least gap between two runs sharing one lane height
    const widest = universe.reduce((most, edge) => Math.max(most, edge.w || 0), 0);
    const LANE = Math.max(5, Math.ceil(widest + 1));
    const GUT_MARGIN = 8, CLEAR = 12, TOP_CLEAR = 6, RUN_GAP = 12;
    const isPort = id => id.startsWith("wall:");

    // 1) wall columns
    const portW = WALL - 16;
    const cols = {
      left: this._portColumn(this._portGroups(model, "left"), portW),
      right: this._portColumn(this._portGroups(model, "right"), portW) };
    const wallW = { left: cols.left.ports.length ? WALL : PAD,
      right: cols.right.ports.length ? WALL : PAD };

    // 2) gutter sides and widths, over each distinct edge once: a wall edge
    // takes its own wall's side, an inner edge whichever gutter carries fewer
    // so far, and each gutter is one lane wide per edge it may carry, so a
    // busier file gets a wider gutter rather than merged lines
    const edges = [], keys = new Set();
    universe.forEach(edge => {
      const key = this._edgeKey(edge);
      if (!keys.has(key)) { keys.add(key); edges.push(edge); }
    });
    const side = new Map(), count = { left: 0, right: 0 };
    edges.forEach(edge => {
      if (isPort(edge.s)) side.set(edge, "left");
      else if (isPort(edge.t)) side.set(edge, "right");
      else return;
      count[side.get(edge)]++;
    });
    edges.forEach(edge => {
      if (side.has(edge)) return;
      const lighter = count.left <= count.right ? "left" : "right";
      side.set(edge, lighter);
      count[lighter]++;
    });
    // a gutter's width: one lane per edge it carries, inside its two margins
    const gutW = s => count[s] ? 2 * GUT_MARGIN + (count[s] - 1) * LANE : GUT_MARGIN;

    // 3) horizontal bands -- the content column takes whatever of TARGET the
    // walls and gutters leave, never under CMIN; a row below a side's wall
    // and gutter lanes may later spread across that side too
    const cx = wallW.left + gutW("left");
    const cw = Math.max(CMIN, TARGET - cx - gutW("right") - wallW.right);
    const width = cx + cw + gutW("right") + wallW.right;
    cols.left.x = 8;
    cols.right.x = width - WALL + 8;
    const portBox = { left: new Map(), right: new Map() };
    ["left", "right"].forEach(s => cols[s].ports.forEach(port => {
      port.x = cols[s].x;
      portBox[s].set("wall:" + port.data.fileIdx, port);
    }));
    const fnIds = model.order.filter(id => model.byId.get(id).kind === "fn");
    const defIds = model.order.filter(id => model.byId.get(id).kind === "def");
    const cardGroups = this._cardGroups(model);
    // CARD_MIN: the narrowest a card in a multi-column grid row is drawn;
    // CARD_GAP: the space between two cards of one row
    const CARD_MIN = 190, CARD_GAP = 12;

    // 4)-6) one placement of every row and route, for a given widening:
    // `wide[s]` is the first row index allowed to spread across side s's
    // wall and gutter, Infinity when none is
    const place = wide => {
      const boxes = new Map();
      // a row's horizontal extent: the content column, reaching out to the
      // drawing's padding on each side this row is allowed to widen onto
      const extent = i => {
        const x0 = i >= wide.left ? PAD : cx;
        const x1 = i >= wide.right ? width - PAD : cx + cw;
        return { x0, w: x1 - x0 };
      };
      const rows = [];
      boxes.set("mod", { x: cx, y: 0, w: cw, h: 34 });
      rows.push({ ids: ["mod"], gap: PAD + 4 });
      // chips flow left to right, wrapping rows, each sized for its label
      // AND its badge together, each on its own end with its own gap, so the
      // badge's glyphs never overlap the label's own tail
      let row = [], rowX = extent(rows.length).x0;
      const closeRow = () => {
        rows.push({ ids: row, gap: rows.length === 1 ? 14 : 10 });
        row = [];
        rowX = extent(rows.length).x0;
      };
      // one chip, placed on the current row or the next one
      const chip = (id, text, badge) => {
        const badgeW = badge ? textW(badge, 9.5, true) + 14 : 0;
        const label = fit(text, Math.min(220, cw - badgeW - 22), 12, true);
        const w = Math.min(cw, Math.max(90, textW(label, 12, true) + 22 + badgeW));
        const ext = extent(rows.length);
        if (row.length && rowX + w > ext.x0 + ext.w) closeRow();
        boxes.set(id, { x: rowX, y: 0, w, h: 32, label, badge });
        row.push(id);
        rowX += w + 10;
      };
      fnIds.forEach(id => {
        const entry = model.byId.get(id);
        chip(id, entry.name, this._fnBadge(entry.row, model.node.test_note));
      });
      if (row.length) closeRow();
      // every other definition below the functions, on rows of its own: its
      // kind and its name, with no badge, since no call is recorded for it
      defIds.forEach(id => {
        const entry = model.byId.get(id);
        chip(id, entry.row.kind + " " + entry.name, "");
      });
      if (row.length) closeRow();
      // cards flow, group by group, into grid rows of as many equal columns
      // as the row's extent holds at CARD_MIN each (one column, up to 520
      // wide, when it holds fewer than two); each card is as tall as
      // ObjectCard sizes it at that width
      let firstCardRow = true;
      const firstCard = rows.length;
      cardGroups.forEach(group => {
        for (let i = 0; i < group.length;) {
          const ext = extent(rows.length);
          const perRow = Math.max(1, Math.floor((ext.w + CARD_GAP) / (CARD_MIN + CARD_GAP)));
          const cardW = Math.min(520, Math.floor((ext.w - (perRow - 1) * CARD_GAP) / perRow));
          const ids = group.slice(i, i + perRow);
          ids.forEach((id, j) => {
            const entry = model.byId.get(id);
            // an object row's capped card, or the card saying why a
            // definition with no object row lists no members
            const card = entry.objRow ? ObjectCard.measure(entry.objRow, cardW, true)
              : ObjectCard.memberless(entry.row, model.hasObjects, cardW);
            boxes.set(id, { x: ext.x0 + j * (cardW + CARD_GAP), y: 0, w: card.w, h: card.h, card });
          });
          rows.push({ ids, gap: firstCardRow ? 16 : 14 });
          firstCardRow = false;
          i += ids.length;
        }
      });
      const rowOf = new Map();
      rows.forEach((r, i) => r.ids.forEach(id => rowOf.set(id, i)));

      // 4) pins: every edge end gets its own point on its box's border,
      // ordered along that border by where the edge heads -- left-gutter
      // edges first, same-row edges by the other box's position, right-gutter
      // edges last -- so the runs leaving one box do not cross each other
      const endBox = (edge, role) => isPort(edge[role])
        ? portBox[role === "s" ? "left" : "right"].get(edge[role]) : boxes.get(edge[role]);
      const routed = edges.filter(edge => endBox(edge, "s") && endBox(edge, "t"));
      const sameRow = edge => !isPort(edge.s) && !isPort(edge.t) &&
        rowOf.get(edge.s) === rowOf.get(edge.t);
      const ends = new Map();
      routed.forEach(edge => ["s", "t"].forEach(role => {
        const otherRole = role === "s" ? "t" : "s";
        const box = endBox(edge, role), other = endBox(edge, otherRole);
        const otherRow = isPort(edge[otherRole]) ? -1 : rowOf.get(edge[otherRole]);
        let rank;
        if (isPort(edge[role])) rank = otherRow * 1e4 + other.x;
        else if (sameRow(edge)) {
          // a self-edge's two ends sit either side of the box's middle
          rank = edge.s === edge.t ? box.x + box.w / 2 + (role === "s" ? -1 : 1)
            : other.x + other.w / 2;
        } else rank = (side.get(edge) === "left" ? -1e7 : 1e7) + otherRow * 1e4 + other.x;
        if (!ends.has(box)) ends.set(box, []);
        ends.get(box).push({ edge, role, rank });
      }));
      const pin = new Map();
      const pinOf = (edge, role) => pin.get(edge)[role];
      ends.forEach((list, box) => {
        list.sort((a, b) => a.rank - b.rank);
        list.forEach((end, i) => {
          // the ends share the border evenly, a port's down its side, a box's along its top
          const share = (i + 1) / (list.length + 1);
          const v = box.isPort ? box.y + box.h * share : box.x + box.w * share;
          if (!pin.has(end.edge)) pin.set(end.edge, {});
          pin.get(end.edge)[end.role] = Math.round(v * 2) / 2;
        });
      });
      // a port end's horizontal run, kept as the span it may cover between
      // the port and the content column, so no channel lane is ever given the
      // same height over the same stretch
      const portRuns = [];
      routed.forEach(edge => {
        if (isPort(edge.s)) portRuns.push({ y: pinOf(edge, "s"), x0: WALL - 8, x1: cx });
        else if (isPort(edge.t)) {
          portRuns.push({ y: pinOf(edge, "t"), x0: cx + cw, x1: width - WALL + 8 });
        }
      });

      // 5) rows top to bottom, each channel sized to its own lanes: a run's
      // span reaches from its pin to the far side of its gutter, so any two
      // runs heading into one gutter always take different lanes. Longest
      // runs take the highest lanes, so a shorter run beside them stays
      // below and never crosses their pins' rising legs
      const lane = new Map();
      // two runs clash when their spans, each widened by RUN_GAP, overlap
      const clash = (a, b) => a.x0 < b.x1 + RUN_GAP && b.x0 < a.x1 + RUN_GAP;
      const rowBottom = [];
      let top = 0;
      rows.forEach(r => {
        const runs = [];
        r.ids.forEach(id => (ends.get(boxes.get(id)) || []).forEach(end => {
          const edge = end.edge;
          if (sameRow(edge)) {
            if (end.role !== "s") return;
            const a = pinOf(edge, "s"), b = pinOf(edge, "t");
            runs.push({ edge, roles: ["s", "t"], x0: Math.min(a, b), x1: Math.max(a, b) });
          } else {
            const p = pinOf(edge, end.role);
            runs.push(side.get(edge) === "left"
              ? { edge, roles: [end.role], x0: wallW.left, x1: p }
              : { edge, roles: [end.role], x0: p, x1: width - wallW.right });
          }
        }));
        runs.sort((a, b) => (b.x1 - b.x0) - (a.x1 - a.x0));
        const levels = [];
        let deepest = -1;
        runs.forEach(run => {
          let j = 0, y = top + TOP_CLEAR;
          // the first lane no run already on it clashes with, and no port's
          // own run crosses at that height
          while ((levels[j] || []).some(other => clash(other, run)) ||
              portRuns.some(p => Math.abs(p.y - y) < LANE && clash(p, run))) {
            j++;
            y = top + TOP_CLEAR + j * LANE;
          }
          (levels[j] = levels[j] || []).push(run);
          deepest = Math.max(deepest, j);
          if (!lane.has(run.edge)) lane.set(run.edge, {});
          run.roles.forEach(role => { lane.get(run.edge)[role] = y; });
        });
        // the row sits below its own gap, or below its deepest lane and an
        // arrowhead's clearance, whichever is lower
        const rowTop = Math.max(top + r.gap,
          deepest < 0 ? 0 : top + TOP_CLEAR + deepest * LANE + CLEAR);
        let rowH = 0;
        r.ids.forEach(id => {
          const box = boxes.get(id);
          box.y = rowTop;
          rowH = Math.max(rowH, box.h);
        });
        top = rowTop + rowH;
        rowBottom.push(top);
      });

      // 6) gutter lanes: wall edges nearest their wall (lowest port pin
      // outermost), inner edges nearest the content (longest span outermost),
      // so nested spans never cross each other; then every path
      const gutX = new Map();
      ["left", "right"].forEach(s => {
        const list = routed.filter(edge => side.get(edge) === s && !sameRow(edge));
        const portRole = s === "left" ? "s" : "t";
        const span = edge => Math.abs(lane.get(edge).s - lane.get(edge).t);
        const outer = list.filter(edge => isPort(edge[portRole]))
          .sort((a, b) => pinOf(b, portRole) - pinOf(a, portRole));
        const inner = list.filter(edge => !isPort(edge[portRole])).sort((a, b) => span(b) - span(a));
        outer.concat(inner).forEach((edge, i) => gutX.set(edge, s === "left"
          ? wallW.left + GUT_MARGIN + i * LANE
          : width - wallW.right - GUT_MARGIN - i * LANE));
      });
      const routes = new Map();
      routed.forEach(edge => {
        const sb = endBox(edge, "s"), tb = endBox(edge, "t");
        const ln = lane.get(edge) || {}, gx = gutX.get(edge);
        let d;
        if (isPort(edge.s)) {
          // a port end has no channel leg: one run from the port's inner
          // border straight to the gutter lane
          d = "M" + (sb.x + sb.w) + "," + pinOf(edge, "s") + " H" + gx + " V" + ln.t +
            " H" + pinOf(edge, "t") + " V" + tb.y;
        } else if (isPort(edge.t)) {
          d = "M" + pinOf(edge, "s") + "," + sb.y + " V" + ln.s + " H" + gx +
            " V" + pinOf(edge, "t") + " H" + tb.x;
        } else if (sameRow(edge)) {
          // two ends in one row skip the gutter and cross their shared channel
          d = "M" + pinOf(edge, "s") + "," + sb.y + " V" + ln.s + " H" + pinOf(edge, "t") +
            " V" + tb.y;
        } else {
          // pin -> channel lane -> gutter lane -> target's channel lane -> pin
          d = "M" + pinOf(edge, "s") + "," + sb.y + " V" + ln.s + " H" + gx + " V" + ln.t +
            " H" + pinOf(edge, "t") + " V" + tb.y;
        }
        routes.set(this._edgeKey(edge), d);
      });
      return { boxes, rows, rowOf, rowBottom, firstCard, routed, sameRow, routes, top };
    };

    // the first row from which every later row may spread across side s:
    // a card row (a chip row stays in the content column, aligned with the
    // chips above it), past the last row any of that side's gutter lanes
    // reaches, and with the channel above it wholly below that side's wall
    // column, so a widened row never meets a port, a port's run or a lane
    const freeRow = (plan, s) => {
      let last = 0;
      plan.routed.forEach(edge => {
        if (side.get(edge) !== s || plan.sameRow(edge)) return;
        [edge.s, edge.t].forEach(id => { if (!isPort(id)) last = Math.max(last, plan.rowOf.get(id)); });
      });
      const wallBottom = cols[s].ports.length ? cols[s].bottom : 0;
      let i = Math.max(last + 1, plan.firstCard);
      while (i < plan.rows.length && plan.rowBottom[i - 1] < wallBottom) i++;
      return i < plan.rows.length ? i : Infinity;
    };
    // place every row in the content column first; then widen the rows past
    // each side's free row, keeping the widened placement only when its own
    // rows still clear both sides -- a side that fails starts one row later,
    // and after a few tries the content-column placement stands
    let plan = place({ left: Infinity, right: Infinity });
    const wide = { left: freeRow(plan, "left"), right: freeRow(plan, "right") };
    for (let tries = 0; tries < 6 && (wide.left !== Infinity || wide.right !== Infinity); tries++) {
      const widened = place(wide);
      const failing = ["left", "right"].filter(s =>
        wide[s] !== Infinity && freeRow(widened, s) > wide[s]);
      if (!failing.length) { plan = widened; break; }
      failing.forEach(s => {
        wide[s] = wide[s] + 1 < widened.rows.length ? wide[s] + 1 : Infinity;
      });
    }
    const height = Math.ceil(Math.max(plan.top, cols.left.bottom, cols.right.bottom) + PAD);
    return { boxes: plan.boxes, cols, routes: plan.routes, width, height };
  }

  /* Group this file's cards in the order the grid flows them.
   * Logic: cards in a same-file inheritance chain come first, one group per
   *   depth so every base sits above its subclasses; then the rest; each
   *   group in definition order. A card's bases are read through `_baseId`,
   *   the same map its inheritance edges use.
   * @param model: this file's built node model (object)
   * @return: the groups, each an array of card ids; each group starts a
   *   new grid row (array)
   */
  _cardGroups(model) {
    // a card's own line: its definition's, or its object row's when it has no definition
    const lineOf = id => {
      const entry = model.byId.get(id);
      return entry.row ? entry.row.line : entry.objRow.def_line;
    };
    const ids = model.order.filter(id => {
      const kind = model.byId.get(id).kind;
      return kind === "cls" || kind === "rec";
    }).sort((a, b) => lineOf(a) - lineOf(b));
    const cards = new Set(ids);
    // each card's bases drawn on this same page, from its own bases_resolved
    const basesOf = new Map();
    const isBase = new Set();
    ids.forEach(id => {
      const objRow = model.byId.get(id).objRow;
      const bases = ((objRow && objRow.bases_resolved) || [])
        .map(base => this._baseId(model, base))
        .filter(baseId => baseId && cards.has(baseId) && baseId !== id);
      basesOf.set(id, bases);
      bases.forEach(baseId => isBase.add(baseId));
    });
    // a card's depth is one below its deepest base; a chain that loops back
    // on itself stops at the card already being measured
    const depth = new Map();
    const depthOf = (id, open) => {
      if (depth.has(id)) return depth.get(id);
      if (open.has(id)) return 0;
      open.add(id);
      const d = basesOf.get(id).reduce((most, baseId) => Math.max(most, depthOf(baseId, open) + 1), 0);
      open.delete(id);
      depth.set(id, d);
      return d;
    };
    const bands = [];
    const rest = [];
    ids.forEach(id => {
      if (!isBase.has(id) && !basesOf.get(id).length) { rest.push(id); return; }
      const d = depthOf(id, new Set());
      (bands[d] = bands[d] || []).push(id);
    });
    return bands.filter(Boolean).concat(rest.length ? [rest] : []);
  }

  /* One edge's identity across renders: its kind and both end ids, so the
   * route laid out for the every-connection set is found again for the same
   * edge in any narrower state.
   * @param edge: {s, t, kind} (object)
   * @return: the key (string)
   */
  _edgeKey(edge) {
    return edge.kind + "|" + edge.s + ">" + edge.t;
  }

  /* Stack one wall column top to bottom, positions only (x is set by `_layout`).
   * Logic: a folder heading per group, up to 4 ports per folder, each as
   *   tall as its wrapped line rows, then a "+N more files" line for the
   *   folder's ports past the cap.
   * @param groups: this side's folder groups, from `_portGroups` (array)
   * @param w: a port box's width (number)
   * @return: {items, ports, bottom} -- `items` in drawing order, each a
   *   {label, cls, y} heading line or a port {data, isPort, x, y, w, h,
   *   textY, lineRows}; `lineRows` holds each drawn line with its wrapped
   *   rows; `ports` the port entries alone (object)
   */
  _portColumn(groups, w) {
    const items = [], ports = [];
    let y = 16;
    groups.forEach(group => {
      items.push({ label: fit(group.folder, w - 10, 10.5, true), cls: "iv-wall-folder", y });
      y += 16;
      group.ports.slice(0, 4).forEach(port => {
        // the first three lines, each wrapped to its own rows inside the
        // port (a continuation row sits 6 further in, so rows are 22 short
        // of the port's width), then one "+N more" row for the rest
        const lineRows = port.lines.slice(0, 3)
          .map(line => ({ line, rows: this._portLineRows(line, w - 22) }));
        const shown = lineRows.reduce((n, entry) => n + entry.rows.length, 0) +
          (port.lines.length > 3 ? 1 : 0);
        // tall enough for its text rows and for one pin per line it may connect
        const h = Math.max(14 + shown * 13, (port.lines.length + 1) * 7);
        const entry = { data: port, isPort: true, x: 0, y: y - 11, w, h, textY: y, lineRows };
        items.push(entry);
        ports.push(entry);
        y += h + 7;
      });
      if (group.ports.length > 4) {
        const more = group.ports.length - 4;
        items.push({ label: "+" + countNoun(more, "more file", "more files"),
          cls: "iv-more", y });
        y += 16;
      }
      y += 10;
    });
    return { items, ports, bottom: y };
  }

  /* ---- edges: local always, cross-file only under a pin or every connection ---- */

  /* Build this file's edge set and the subset this state draws.
   * Logic: local edges from `inside.by`, resolved bases and held fields,
   *   then name-matched edges `inside.by` never recorded, then both walls'
   *   graded edges; a name the file defines more than once matches no node,
   *   and an attribute call `x.name()` matches only a method; a pin or the
   *   every-connection switch decides which beyond `local` are visible.
   *   A shape's call to a name the file defines more than once is counted,
   *   call site by call site, unless it is a bare call and `inside.by` or
   *   `inside.untied` already records a call from that caller's name to
   *   that name (the in-file count holds bare calls alone); a bare call and
   *   a call written on an object are counted apart.
   * @param model: this file's built node model (object)
   * @param focus: the pinned node id, or null (string or null)
   * @param showAll: whether every connection is being drawn (bool)
   * @return: {local, crossOnly, wallLines, visible, matched, sharedNameCalls,
   *   sharedNameObjectCalls, totalWallPairs, drawnWallPairs} --
   *   `sharedNameCalls` the bare call sites counted above and
   *   `sharedNameObjectCalls` those written on an object, which no edge
   *   stands for (object)
   */
  _edges(model, focus, showAll) {
    const node = model.node, byId = model.byId, byName = model.byName;
    const local = [], crossOnly = [], wallLines = { left: [], right: [] };
    let matched = 0;
    // the one node a name resolves to, or undefined when the file defines
    // that name more than once: a lookup by name cannot tell same-named
    // definitions apart (a nested helper each test defines, a method two
    // classes share), so such a name resolves to no node and draws no edge
    // rather than crediting whichever definition comes first
    const onlyIdFor = name => {
      const ids = byName.get(name) || [];
      return ids.length === 1 ? ids[0] : undefined;
    };
    // within-file calls: fns[].inside.by, the calling function named by its
    // own name (or "<module>" for top-level code), always drawn
    (node.fns || []).forEach(row => {
      if (!this._callable.has(row.kind) || !row.inside || !row.inside.by) return;
      const targetId = "fn:" + row.line;
      row.inside.by.forEach(pair => {
        const callerName = pair[0];
        const sourceId = callerName === "<module>" ? "mod" : onlyIdFor(callerName);
        if (sourceId && byId.has(sourceId)) {
          local.push({ s: sourceId, t: targetId, kind: "call", n: pair[1] });
        }
      });
    });
    // inheritance and composition, same-file only, always drawn: both ends
    // read through `objId`, so an edge leaves the card its object row draws in
    (node.objects || []).forEach(objRow => {
      const selfId = model.objId.get(objRow);
      if (!selfId) return;
      (objRow.bases_resolved || []).forEach(base => {
        const baseId = this._baseId(model, base);
        if (baseId && baseId !== selfId) local.push({ s: selfId, t: baseId, kind: "isa" });
      });
      (objRow.holds || []).forEach(held => {
        const heldId = this._heldId(model, held);
        if (heldId) local.push({ s: selfId, t: heldId, kind: "has", label: held.field });
      });
    });
    // builds / name-matched: a function's own shape calling a name this
    // file defines exactly once that `inside.by` did not already record --
    // hidden unless pinned or every connection is drawn
    const recordedPairs = new Set(local.filter(edge => edge.kind === "call")
      .map(edge => edge.s + ">" + edge.t));
    // an attribute call `x.name()` reaches whatever `x` holds -- another
    // module, a dict, an instance -- so it can only be a call of this
    // file's own row when that row is a method; a bare `name()` call
    // resolves in this file's scope and matches any row of that name
    const METHOD_KINDS = new Set(["method", "getter", "setter"]);
    const callCanReach = (call, entry) => call.kind !== "attribute" ||
      (entry.kind === "fn" && METHOD_KINDS.has(entry.row.kind));
    // every call the in-file count records, tied (`inside.by`) or tied to no
    // definition (`inside.untied`), as "caller name>callee name": the count
    // holds only bare calls, so a shape's bare call it holds is already
    // spoken for and is not counted again below, while a call written on an
    // object never is
    const recordedNames = new Set();
    (node.fns || []).forEach(row => {
      if (!this._callable.has(row.kind) || !row.inside) return;
      (row.inside.by || []).concat(row.inside.untied || [])
        .forEach(pair => recordedNames.add(pair[0] + ">" + row.name));
    });
    let sharedNameCalls = 0, sharedNameObjectCalls = 0;
    (node.fns || []).forEach(row => {
      if (!this._callable.has(row.kind)) return;
      const shape = node.shapes && node.shapes[String(row.line)];
      if (!shape || !shape.calls) return;
      const sourceId = "fn:" + row.line;
      const seen = new Set();
      shape.calls.forEach(call => {
        // a call to a name more than one definition here answers to ends on
        // none of them; it is counted when it can reach one of them and,
        // for a bare call, the in-file count does not already record it
        // from this caller. A bare call resolves in this file's scope, so
        // it reaches one of them; a call on an object is tied to this file
        // by its name alone, so it is counted apart
        const sharing = byName.get(call.name) || [];
        // a bare call the in-file count already holds from this caller
        const recorded = call.kind === "name" && recordedNames.has(row.name + ">" + call.name);
        if (sharing.length > 1 && sharing.some(id => callCanReach(call, byId.get(id))) && !recorded) {
          if (call.kind === "attribute") sharedNameObjectCalls++;
          else sharedNameCalls++;
        }
        const targetId = onlyIdFor(call.name);
        if (!targetId || targetId === sourceId || seen.has(call.name)) return;
        if (!callCanReach(call, byId.get(targetId))) return;
        seen.add(call.name);
        if (recordedPairs.has(sourceId + ">" + targetId)) return;
        const kind = byId.get(targetId).kind === "cls" ? "builds" : "named";
        crossOnly.push({ s: sourceId, t: targetId, kind });
        matched++;
      });
    });
    // the wall: every caller/callee file this file's own data names, graded
    // per target function, drawn as an edge to the port only under a pin or
    // every connection
    const inboundPairs = this._inboundPairs(model);
    const outboundPairs = this._outboundPairs(model);
    wallLines.left = this._wallEdges(model, "left", inboundPairs);
    wallLines.right = this._wallEdges(model, "right", outboundPairs);
    const visible = local.slice();
    // the name-matched edges this state draws: all of them, the pinned
    // node's own, or none
    const matchedDrawn = showAll ? crossOnly
      : (focus ? crossOnly.filter(edge => edge.s === focus || edge.t === focus) : []);
    visible.push(...matchedDrawn);
    // every connection overrides the pin's restriction rather than being
    // narrowed by it -- "every connection" means every connection
    const wallVisible = (showAll || focus) ? wallLines.left.concat(wallLines.right)
      .filter(edge => showAll || edge.t === focus || edge.s === focus) : [];
    return { local, crossOnly, wallLines, visible: visible.concat(wallVisible), matched,
      sharedNameCalls, sharedNameObjectCalls,
      totalWallPairs: inboundPairs.length + outboundPairs.length,
      drawnWallPairs: wallLines.left.length + wallLines.right.length };
  }

  /* Build one wall's edges between its drawn ports and the nodes they name.
   * Logic: keeps the pairs whose port the column actually draws, drops a pair
   *   with no inner endpoint, and weights each edge by its call-site count.
   * @param model: this file's built node model (object)
   * @param side: "left" (inbound) or "right" (outbound) (string)
   * @param pairs: this side's graded pairs, from `_inboundPairs`/
   *   `_outboundPairs` (array)
   * @return: {s, t, kind, grade, w} edges between a wall port id and the
   *   node it names -- kind "wall", or "named" for a pair only attribute
   *   calls back (array)
   */
  _wallEdges(model, side, pairs) {
    // only a file whose OWN port actually got drawn (the wall caps each
    // folder at its first four, by total sites) has a box to connect a
    // line to -- an edge to an overflowed port would count in the footer
    // without a line anyone could see, so it is dropped here instead
    const visible = this._visiblePortFiles(model, side);
    const edges = [];
    pairs.filter(pair => visible.has(pair.fileIdx)).forEach(pair => {
      const s = side === "left" ? "wall:" + pair.fileIdx : pair.sourceId;
      const t = side === "left" ? pair.targetId : "wall:" + pair.fileIdx;
      // a right-side pair with no single function to credit has no honest
      // inner endpoint: its port's text counts it, and no line is drawn
      if (!s || !t) return;
      // a pair only attribute calls back is never stated as definite: it is
      // drawn as a name-matched edge, dashed and counted as one
      if (pair.grade === "m") {
        edges.push({ s, t, kind: "named", grade: pair.grade });
        return;
      }
      // stroke width grows with the log of the call-site count
      edges.push({ s, t, kind: "wall", grade: pair.grade,
        w: 1 + Math.log2(Math.max(1, pair.sites)) });
    });
    return edges;
  }

  /* This file's inbound pairs: every caller file and the specific row of
   * this file's own it names, graded by whether that caller's own shapes
   * actually name it back.
   * @param model: this file's built node model (object)
   * @return: [{fileIdx, targetId, targetName, sites, grade, callers}] --
   *   `callers` the caller file's functions that name the target (array)
   */
  _inboundPairs(model) {
    const nodes = this.data.nodes;
    const pairs = [];
    // every row this file's own payload gives a `callers` list -- a
    // function's, or often a class's (the engine credits a construction to
    // the class's own name) -- so both kinds of row are read here for the
    // wall to name every caller
    (model.node.fns || []).forEach(row => {
      if (!row.callers) return;
      const targetId = this._callable.has(row.kind) ? "fn:" + row.line : "cls:" + row.line;
      row.callers.forEach(pair => {
        const callerIdx = pair[0], sites = pair[1];
        const graded = this._grade(nodes[callerIdx], row.name, sites);
        pairs.push({ fileIdx: callerIdx, targetId, targetName: row.name, sites,
          grade: graded.grade, callers: graded.callers });
      });
    });
    return pairs;
  }

  /* This file's outbound pairs: every callee file this file's own shapes
   * reach, graded by how many of this file's own calls can be attributed
   * to a specific one of its functions.
   * @param model: this file's built node model (object)
   * @return: [{fileIdx, targetId, sourceId, sites, grade, callers}] --
   *   `sourceId` is set only where one function is the whole attribution:
   *   grade "a", or grade "m" with a single candidate; `callers` names
   *   every contributing function (array)
   */
  _outboundPairs(model) {
    const node = model.node, nodes = this.data.nodes;
    const pairs = [];
    // every call edge leaving this file: `t` the callee's index, `w` its sites
    const calls = (this.data.edges || []).filter(edge => edge.k === "call" &&
      edge.s === model.nodeIndex);
    calls.forEach(callEdge => {
      const neighbourNode = nodes[callEdge.t];
      const definedNames = new Set(
        (neighbourNode.fns || []).concat(neighbourNode.others || []).map(row => row.name));
      // `bare`: how many of the hits are bare `name()` calls, the one form
      // the scan resolves by name alone
      let hits = 0, bare = 0;
      const contributors = [];
      if (model.hasShapes) {
        (node.fns || []).forEach(row => {
          if (!this._callable.has(row.kind)) return;
          const shape = node.shapes && node.shapes[String(row.line)];
          if (!shape || !shape.calls) return;
          const mine = shape.calls.filter(call => definedNames.has(call.name));
          if (mine.length) {
            hits += mine.length;
            bare += mine.filter(call => call.kind !== "attribute").length;
            contributors.push(row);
          }
        });
      }
      let grade;
      if (!model.hasShapes) grade = "e";
      else if (!hits) grade = "d";
      // m: only attribute calls name it, and the scan does not record what
      // they were called on -- candidates, never a definite attribution
      else if (!bare) grade = "m";
      else if (hits === callEdge.w && contributors.length === 1) grade = "a";
      else if (hits === callEdge.w) grade = "b";
      else grade = "c";
      // the inner endpoint this edge is drawn from is only ever the one
      // function grade "a" names: that is the single case where every site
      // is accounted for by exactly one contributor, so the attribution is
      // true rather than a guess -- or the one candidate of a grade "m"
      // line, whose edge is drawn dashed as a name-matched one. Grades
      // b/c/d/e carry no sourceId -- the port's own grade line already says
      // why ("several functions", "maybe", "unresolved", "not traced"), and
      // a line drawn to one chip would claim more than that text does.
      const single = contributors.length === 1 ? "fn:" + contributors[0].line : null;
      pairs.push({ fileIdx: callEdge.t, targetId: "wall:" + callEdge.t,
        sourceId: grade === "a" || grade === "m" ? single : null, sites: callEdge.w, grade,
        callers: contributors.map(row => row.name) });
    });
    return pairs;
  }

  /* The file indices this wall actually draws a port box for -- the same
   * per-folder cap `_portColumn` applies -- so an edge is never promised to
   * a port the column itself left folded into "+N more".
   * @param model: the built node model (object)
   * @param side: "left" or "right" (string)
   * @return: the visible caller/callee file indices (Set)
   */
  _visiblePortFiles(model, side) {
    const ids = new Set();
    this._portGroups(model, side).forEach(group => {
      group.ports.slice(0, 4).forEach(port => ids.add(port.fileIdx));
    });
    return ids;
  }

  /* Grade how well a caller's own data names this file's function, and name
   * the caller's functions that call it. `_outboundPairs` grades the
   * outbound side the same way.
   * Logic: no shapes is "e"; otherwise each callable row whose shape calls
   *   the target adds its sites and its name; no hits is "d"; hits made of
   *   attribute calls alone are "m", since the scan does not record what an
   *   attribute call was called on; otherwise hits equal to the recorded
   *   sites is "a" (one function) or "b" (several), else "c".
   * @param callerNode: the file the edge comes from (object)
   * @param targetName: the function name being called in THIS file (string)
   * @param sites: the recorded call-site count for this pair (number)
   * @return: {grade: "a"|"b"|"c"|"d"|"e"|"m", callers: the calling
   *   functions' names in the caller file's own order, empty for "d" and
   *   "e"} (object)
   */
  _grade(callerNode, targetName, sites) {
    // e: the caller's language is not traced at function level at all
    if (!("shapes" in callerNode)) return { grade: "e", callers: [] };
    // `bare`: how many of the hits are bare `name()` calls
    let hits = 0, bare = 0;
    const callers = [];
    (callerNode.fns || []).forEach(row => {
      if (!this._callable.has(row.kind)) return;
      const shape = callerNode.shapes[String(row.line)];
      if (!shape || !shape.calls) return;
      const mine = shape.calls.filter(call => call.name === targetName);
      if (mine.length) {
        hits += mine.length;
        bare += mine.filter(call => call.kind !== "attribute").length;
        callers.push(row.name);
      }
    });
    // d: the caller has shapes and still names nothing here
    if (!hits) return { grade: "d", callers };
    // m: only attribute calls name it -- candidates, never a definite one
    if (!bare) return { grade: "m", callers };
    // a: one function accounts for every site; b: several together do
    if (hits === sites) return { grade: callers.length === 1 ? "a" : "b", callers };
    // c: the named sites do not sum to the recorded count -- a "maybe"
    return { grade: "c", callers };
  }

  /* ---- drawing ---- */

  /* Draw the whole Inside SVG: the walled background, the edges, then every
   * node on top of them -- module bucket, function chips, cards -- each
   * carrying its own dim/pinned state for this render.
   * @param model: this file's built node model (object)
   * @param layout: this render's box positions, from `_layout` (object)
   * @param edgeSet: this render's edges, from `_edges` (object)
   * @param focus: the pinned node id, or null (string or null)
   * @return: the `<svg>` markup for the whole drawing (string)
   */
  _draw(model, layout, edgeSet, focus) {
    // the drawing at its own size: width and height equal its viewBox, and
    // the stylesheet only ever shrinks it to its column
    let body = '<svg class="iv-canvas" viewBox="0 0 ' + layout.width + " " + layout.height +
      '" width="' + layout.width + '" height="' + layout.height + '" role="group" ' +
      'aria-label="Inside view">';
    body += this._defs();
    // clicking empty canvas clears a pinned focus, the same action the
    // toolbar's own "Clear focus" chip takes -- so this background rect
    // carries the identical ivclear control rather than needing its own.
    // A pointer target only, never a tab stop: it has no accessible name,
    // and the keyboard already has that chip and Escape for the same action
    body += '<rect class="iv-wall" x="1" y="1" width="' + (layout.width - 2) +
      '" height="' + (layout.height - 2) + '" rx="10" data-lb="ivclear|"/>';
    // both wall columns; an empty wall's sentence is HTML below the canvas,
    // since it runs well past a port column's own width
    body += ["left", "right"].map(side =>
      this._drawPortColumn(layout.cols[side], side, edgeSet, focus)).join("");
    body += this._drawEdges(layout, edgeSet, focus);
    // the hover ring: every id a node's LOCAL (always-drawn) edges touch,
    // so a plain mouse hover can dim everything else without a re-render
    const ring = new Map();
    // records `to` in the ring of `from`
    const join = (from, to) => (ring.get(from) || ring.set(from, new Set()).get(from)).add(to);
    edgeSet.local.forEach(edge => { join(edge.s, edge.t); join(edge.t, edge.s); });
    model.order.forEach(id => {
      const entry = model.byId.get(id);
      const box = layout.boxes.get(id);
      if (!box) return;
      const dim = !!focus && focus !== id && !this._related(edgeSet, focus, id);
      const rel = [...(ring.get(id) || [])];
      if (entry.kind === "module") body += this._drawModule(box, dim, rel);
      else if (entry.kind === "fn" || entry.kind === "def") {
        body += this._drawChip(id, entry, box, dim, focus === id, rel);
      } else {
        // the card ObjectCard sized for the layout, drawn where the layout
        // put it, carrying this view's own pin, dim and ring
        body += ObjectCard.draw(box.card, { x: box.x, y: box.y,
          cls: "iv-node" + (dim ? " iv-dim" : "") + (focus === id ? " iv-pinned" : ""),
          attrs: { "data-iv-id": id, "data-iv-rel": rel.join(" "),
            "data-lb": "ivfocus|" + id, role: "button", tabindex: "0" } });
      }
    });
    return body + "</svg>";
  }

  /* The marker and pattern definitions every edge and port references by id.
   * @return: one `<defs>` block (string)
   */
  _defs() {
    // markerUnits="userSpaceOnUse", never stroke-width units: a wall edge's
    // stroke grows with its call-site count, and a head that grew with it
    // would reach past the neighbouring pins and merge with their heads --
    // the stroke alone carries the weight, every head is one size. Each
    // marker's viewBox drawing is scaled by 1.4, the default `.iv-edge`
    // stroke width, so an ordinary edge's head keeps its stroke-unit size
    return '<defs>' +
      '<marker id="iv-tri" markerUnits="userSpaceOnUse" viewBox="0 0 12 10" ' +
      'markerWidth="16.8" markerHeight="14" refX="10" refY="5" ' +
      'orient="auto"><path d="M0,0 L10,5 L0,10 Z" class="iv-tri"/></marker>' +
      '<marker id="iv-diamond" markerUnits="userSpaceOnUse" viewBox="0 0 12 12" ' +
      'markerWidth="16.8" markerHeight="16.8" refX="1" refY="6" ' +
      'orient="auto"><path d="M1,6 L6,1 L11,6 L6,11 Z" class="iv-diamond"/></marker>' +
      '<marker id="iv-arrow" markerUnits="userSpaceOnUse" viewBox="0 0 8 8" ' +
      'markerWidth="11.2" markerHeight="11.2" refX="6" refY="4" ' +
      'orient="auto"><path d="M0,0 L8,4 L0,8 Z" class="iv-arrow"/></marker>' +
      // the "not traced" fill every grade-e port reuses, so that one state
      // reads the same wherever it appears on this view
      '<pattern id="iv-hatch" width="6" height="6" patternTransform="rotate(45)" ' +
      'patternUnits="userSpaceOnUse"><rect width="6" height="6" fill="none"/>' +
      '<line x1="0" y1="0" x2="0" y2="6" class="iv-hatch-line"/></pattern>' +
      "</defs>";
  }

  /* Whether a node or port is one hop from the pinned focus, which decides
   * what else a pin dims.
   * Logic: tests every local, name-matched and wall edge for one joining
   *   `focus` and `id` in either direction.
   * @param edgeSet: this render's edges, from `_edges` (object)
   * @param focus: the pinned node or port id (string)
   * @param id: the node or port id being tested (string)
   * @return: whether `id` is one hop from `focus` along a drawn edge (bool)
   */
  _related(edgeSet, focus, id) {
    // wall edges live in `wallLines`, never in `local` or `crossOnly`: left
    // out, a pin on a port would find no relation and dim what it reaches.
    // Every edge touching the focus is drawn under a pin, so testing the
    // whole set here is the same as testing the drawn set
    const all = edgeSet.local.concat(edgeSet.crossOnly,
      edgeSet.wallLines.left, edgeSet.wallLines.right);
    return all.some(edge =>
      (edge.s === focus && edge.t === id) || (edge.t === focus && edge.s === id));
  }

  /* The module-level-code bucket's own box.
   * @param box: this node's {x, y, w, h} (object)
   * @param dim: whether a pinned focus elsewhere dims this box (bool)
   * @param rel: the ids its own local edges touch, for the hover ring (array)
   * @return: one node `<g>` (string)
   */
  _drawModule(box, dim, rel) {
    return '<g class="iv-node iv-module' + (dim ? " iv-dim" : "") + '" ' +
      'data-iv-id="mod" data-iv-rel="' + escMarkup(rel.join(" ")) + '">' +
      '<rect x="' + box.x + '" y="' + box.y + '" width="' + box.w + '" height="' +
      box.h + '" rx="6"/><text x="' + (box.x + 10) + '" y="' + (box.y + box.h / 2 + 4) +
      '" class="iv-label">module-level code</text></g>';
  }

  /* One chip: a function or method with its degree badge (class iv-fn), or
   * another definition named by its kind (class iv-def), its signature as
   * the chip's hover title.
   * @param id: this chip's own node id (string)
   * @param entry: the model entry for this id (object)
   * @param box: this chip's {x, y, w, h, label, badge}, from `_layout` (object)
   * @param dim: whether a pinned focus elsewhere dims this chip (bool)
   * @param pinned: whether this chip itself is the pinned focus (bool)
   * @param rel: the ids this chip's own local edges touch, for the hover
   *   ring (array)
   * @return: one node `<g>` (string)
   */
  _drawChip(id, entry, box, dim, pinned, rel) {
    const esc = escMarkup, row = entry.row, badge = box.badge;
    // the label and the badge share the chip's vertical middle
    const mid = box.y + box.h / 2 + 4;
    return '<g class="iv-node iv-' + entry.kind + (dim ? " iv-dim" : "") +
      (pinned ? " iv-pinned" : "") +
      '" data-iv-id="' + esc(id) + '" data-iv-rel="' + esc(rel.join(" ")) + '" ' +
      'data-lb="ivfocus|' + esc(id) + '" role="button" tabindex="0">' +
      "<title>" + esc(row.sig || row.name) + "</title>" +
      '<rect x="' + box.x + '" y="' + box.y + '" width="' + box.w + '" height="' +
      box.h + '" rx="6"/><text x="' + (box.x + 10) + '" y="' + mid +
      '" class="iv-label">' + esc(box.label) + "</text>" +
      (badge ? '<text x="' + (box.x + box.w - 8) + '" y="' + mid +
        '" text-anchor="end" class="iv-badge">' + esc(badge) + "</text>" : "") +
      "</g>";
  }

  /* The short degree badge a function chip shows in place of a line.
   * Logic: an untraceable row's state first, then a row with no callers data
   *   at all ("not traced"), then cross-file callers, then within-file uses,
   *   then the test-runner or no-call fallback. Read from the row's own data
   *   alone, so a row the call lane traced and found no caller for reads as
   *   the List reads it, whether or not its file's shapes were traced.
   * @param row: the function's own payload row (object)
   * @param testNote: the file's own node.test_note, or undefined when this
   *   is not a test file (string or undefined)
   * @return: the badge text, or "" when the row carries nothing to badge (string)
   */
  _fnBadge(row, testNote) {
    // the phrasing tracks the List view's own sentences (`_fnCallerParts`)
    // so the two views never read as disagreeing about the same row
    if (row.short_name_min) return "too short";
    if (row.untraced) return row.untraced === "kind" ? "not traced" : "ambiguous";
    if (row.same_name_of) return "→ L" + row.same_name_of;
    if (row.ambiguous_definers) return "name in " + countNoun(row.ambiguous_definers, "file", "files");
    if (!("callers" in row)) return row.inside ? "" : "not traced";
    const cross = row.callers.length;
    const inside = row.inside && row.inside.sites;
    if (cross) return "←" + cross + "f";
    if (inside) return "×" + inside;
    // a test file's List view says once that the runner calls its functions,
    // so a test function with no recorded caller says the same here
    if (testNote) return "runner calls it";
    // "no call recorded", never a claim that nothing uses it: the scan reads
    // calls in code it can see, so a function reached only by a framework, a
    // decorator or a route table has no recorded caller while being very much
    // in use. The badge says what was measured, the way the List view's own
    // sentence does
    return "no call recorded";
  }

  /* Caller or callee files grouped into ports by folder, each port carrying
   * its graded target lines, ordered by total sites so the busiest port on
   * a wall is always its first.
   * @param model: the built node model (object)
   * @param side: "left" or "right" (string)
   * @return: folder groups [{folder, totalSites, ports: [{fileIdx,
   *   totalSites, lines}]}], busiest first (array)
   */
  _portGroups(model, side) {
    const nodes = this.data.nodes;
    const pairs = side === "left" ? this._inboundPairs(model) : this._outboundPairs(model);
    const byFile = new Map();
    pairs.forEach(pair => {
      const port = byFile.get(pair.fileIdx) || { fileIdx: pair.fileIdx, totalSites: 0, lines: [] };
      port.totalSites += pair.sites;
      port.lines.push(pair);
      byFile.set(pair.fileIdx, port);
    });
    const ports = [...byFile.values()].sort((a, b) => b.totalSites - a.totalSites);
    const byFolder = new Map();
    ports.forEach(port => {
      const folder = nodes[port.fileIdx].f || "(root)";
      const bucket = byFolder.get(folder) || { folder, ports: [], totalSites: 0 };
      bucket.ports.push(port);
      bucket.totalSites += port.totalSites;
      byFolder.set(folder, bucket);
    });
    return [...byFolder.values()].sort((a, b) => b.totalSites - a.totalSites);
  }

  /* One wall column's markup, from the positions `_portColumn` laid out:
   * its folder headings, "+N more files" lines and ports, each port
   * reachable and pinnable exactly like a node chip or card, and dimmed or
   * pinned under a focus exactly like one too.
   * @param col: this side's laid-out column, from `_layout`'s `cols` (object)
   * @param side: "left" (callers) or "right" (callees) (string)
   * @param edgeSet: this render's edges, from `_edges` (object)
   * @param focus: the pinned node or port id, or null (string or null)
   * @return: the column's markup (string)
   */
  _drawPortColumn(col, side, edgeSet, focus) {
    const esc = escMarkup;
    let g = "";
    col.items.forEach(item => {
      if (!item.isPort) {
        g += '<text x="' + col.x + '" y="' + item.y + '" class="' + item.cls + '">' +
          esc(item.label) + "</text>";
        return;
      }
      const port = item.data, x = item.x, w = item.w;
      const file = this.data.nodes[port.fileIdx];
      const gradeClass = "iv-grade-" + (port.lines[0] ? port.lines[0].grade : "d");
      const portId = "wall:" + port.fileIdx;
      // the hover/focus ring's own relations for this port: the real inner
      // node each of its lines names (a left port's target is always this
      // file's own row; a right port's source is set only for grade "a",
      // the one case `_outboundPairs` trusts)
      const rel = [...new Set(port.lines
        .map(line => side === "left" ? line.targetId : line.sourceId).filter(Boolean))];
      const dim = !!focus && focus !== portId && !this._related(edgeSet, focus, portId);
      // the hover title: the file's whole id, then every line with its sites
      const title = file.id + " — " + port.lines.map(line => this._portLineText(line) +
        " · " + countNoun(line.sites, "site", "sites")).join(" | ");
      let y = item.textY;
      g += '<g class="iv-port ' + gradeClass + (dim ? " iv-dim" : "") +
        (focus === portId ? " iv-pinned" : "") + '" data-iv-id="' + portId +
        '" data-iv-rel="' + esc(rel.join(" ")) + '" data-lb="ivfocus|' + portId +
        '" role="button" tabindex="0">' +
        '<rect x="' + x + '" y="' + item.y + '" width="' + w + '" height="' +
        item.h + '" rx="4"/>' +
        "<title>" + esc(title) + "</title>" +
        '<text x="' + (x + 6) + '" y="' + y + '" class="iv-mono iv-port-file">' +
        esc(fit(file.label, w - 10, 10.5, true)) + "</text>";
      y += 13;
      // each line's rows as `_portColumn` wrapped them: the first at the
      // line's indent, a continuation row indented further; a "maybe" line
      // (grade c or m) is set in italics
      item.lineRows.forEach(entry => {
        const maybe = entry.line.grade === "c" || entry.line.grade === "m";
        const cls = "iv-port-line" + (maybe ? " iv-maybe" : "");
        entry.rows.forEach((row, i) => {
          g += '<text x="' + (x + (i ? 16 : 10)) + '" y="' + y + '" class="' + cls + '">' +
            esc(row) + "</text>";
          y += 13;
        });
      });
      if (port.lines.length > 3) {
        g += '<text x="' + (x + 10) + '" y="' + y + '" class="iv-port-line">+' +
          (port.lines.length - 3) + " more</text>";
      }
      g += "</g>";
    });
    return g;
  }

  /* One port line's sentence, one per grade; an inbound line, and a line
   * only attribute calls back on either side, names the calling functions.
   * @param line: a port line from `_inboundPairs` (with `targetName`) or
   *   `_outboundPairs` (with `fileIdx`), each with `callers` (object)
   * @param shown: how many calling-function names to spell out before the
   *   rest fold into "+k more"; every name when omitted (number)
   * @return: the line's text (string)
   */
  _portLineText(line, shown) {
    const name = line.targetName || this.data.nodes[line.fileIdx].label;
    if (line.grade === "e") return name + ": functions in this language are not traced";
    // the calling functions: "caller(), caller() +k more"
    const names = line.callers || [];
    const count = shown === undefined ? names.length : Math.min(shown, names.length);
    let calls = names.slice(0, count).map(callerName => callerName + "()").join(", ");
    if (count < names.length) calls += " +" + (names.length - count) + " more";
    // only attribute calls name it: candidates, with the reason in words
    if (line.grade === "m") {
      return "maybe: " + name + " ← " + calls + " — called through an attribute; " +
        "the scan does not record what it was called on";
    }
    if (!line.targetName) {
      // an outbound line: the callee file and how its sites are accounted for
      if (line.grade === "a") return name + " — " + countNoun(line.sites, "site", "sites");
      if (line.grade === "b") return name + " — " + line.sites + " sites, several functions";
      if (line.grade === "c") return "maybe: " + name + " — counts differ";
      return name + " — unresolved, no local function names it";
    }
    if (line.grade === "d") return name + " — no function in that file names it";
    // an inbound line: "target ← caller(), caller() +k more"
    if (line.grade === "c") return "maybe: " + name + " ← " + calls + " — counts differ";
    return name + " ← " + calls;
  }

  /* Wrap one port line into the rows its port draws: every row whole, the
   * port's own file name never repeated, and the target's and the first
   * calling function's names always drawn in full.
   * Logic: an outbound line is the short phrase `_outboundRows` gives it,
   *   unless only attribute calls back it; an inbound line draws the target
   *   (after "maybe: " for grades c and m) over the rows its name needs,
   *   then either a short reason (grades d and e) or "← callers" -- every
   *   name when three or fewer call it, else two, then one fewer while the
   *   callers take more rows than the line allows (two for grade c, one
   *   otherwise); when the first name alone still does, it is broken at its
   *   own word boundaries over the rows it needs, followed by "+k more" and
   *   a grade c line's closing words. A grade m line, on either side, ends
   *   with its short reason on rows of its own; on the outbound side, whose
   *   port already names the file, it opens "maybe ← callers".
   * @param line: one port line (object)
   * @param w: the width each row may take (number)
   * @return: the rows to draw (array of string)
   */
  _portLineRows(line, w) {
    const attributeOnly = line.grade === "m";
    if (!line.targetName && !attributeOnly) return this._outboundRows(line, w);
    const maybe = line.grade === "c" || attributeOnly;
    const head = line.targetName ? this._nameRows(maybe ? "maybe: " : "", line.targetName, w) : [];
    // the word an outbound line's callers open with, its target being the port's own file
    const lead = line.targetName ? "" : "maybe ";
    const names = line.callers || [];
    if (!names.length) {
      return head.concat(line.grade === "e" ? "← callers not traced" : "← no function names it");
    }
    const tailRows = line.grade === "c" ? 2 : 1;
    // the callers, from the first " ← " on -- up to a grade m line's reason,
    // which is drawn short below them -- as the rows they wrap to
    const tail = shown => {
      const text = this._portLineText(line, shown);
      const end = attributeOnly ? text.indexOf(" — ") : text.length;
      return this._rows(lead + text.slice(text.indexOf(" ← ") + 1, end), w);
    };
    const reason = attributeOnly ? this._rows("— through an attribute", w) : [];
    let shown = names.length <= 3 ? names.length : 2;
    let callers = tail(shown);
    while (callers.length > tailRows && shown > 1) {
      shown--;
      callers = tail(shown);
    }
    if (callers.length <= tailRows) return head.concat(callers, reason);
    // one name alone still overflows: that name is drawn whole over as many
    // rows as it needs, then "+k more" on its last row or a row of its own,
    // then the "maybe" line's closing words on a row of their own
    const rows = head.concat(this._nameRows(lead + "← ", names[0] + "()", w));
    const more = names.length - 1;
    if (more) {
      const suffix = "+" + more + " more", last = rows[rows.length - 1];
      if (textW(last + " " + suffix, 9.5, true) <= w) rows[rows.length - 1] = last + " " + suffix;
      else rows.push(suffix);
    }
    if (line.grade === "c") rows.push("— counts differ");
    return rows.concat(reason);
  }

  /* The rows an outbound line draws below its port's file name: how the
   * line's sites are accounted for, in a phrase that fits whole, since the
   * port's first row already names the callee file.
   * @param line: one port line from `_outboundPairs` (object)
   * @param w: the width each row may take (number)
   * @return: the rows to draw (array of string)
   */
  _outboundRows(line, w) {
    const sites = countNoun(line.sites, "site", "sites");
    if (line.grade === "a") return [sites];
    if (line.grade === "b") return [sites + ",", "several functions"];
    if (line.grade === "c") return ["maybe — counts differ"];
    if (line.grade === "e") return [sites + ", not traced"];
    return this._rows("unresolved, no local function names it", w);
  }

  /* A port line's text as the rows it wraps to, by graph.js's wrapRows.
   * Logic: an arrow, a dash or a "+k" count is joined to the word after it
   *   by a no-break space, which wrapRows never breaks at, so no row ends
   *   on one; each row then gets its plain space back.
   * @param text: the text to wrap (string)
   * @param w: the widest a row may draw (number)
   * @return: the rows (array of string)
   */
  _rows(text, w) {
    const words = [];
    text.split(" ").forEach(word => {
      const last = words.length ? words[words.length - 1] : null;
      if (last !== null && /^(←|—|\+\d+)$/.test(last)) words[words.length - 1] = last + " " + word;
      else words.push(word);
    });
    return wrapRows(words.join(" "), w, 9.5).map(row => row.replace(/ /g, " "));
  }

  /* Break an identifier over as many rows as it needs, never cutting it.
   * Logic: splits after each underscore and before each capital that
   *   follows a lower-case letter or digit, fills rows greedily with those
   *   pieces (the first row led by `lead`), and splits at the row's width a
   *   piece wider than a whole row, or one that would otherwise leave `lead`
   *   alone on its row.
   * @param lead: the text the first row starts with, such as "← " (string)
   * @param name: the identifier to draw (string)
   * @param w: the widest a row may draw (number)
   * @return: the rows, which joined without separators read `lead + name`
   *   (array of string)
   */
  _nameRows(lead, name, w) {
    // how many characters one row holds at the port line's size
    const room = Math.max(1, Math.floor(w / charAdvance(9.5, true)));
    const rows = [lead];
    name.split(/(?<=_)|(?<=[a-z0-9])(?=[A-Z])/).forEach(piece => {
      while (piece) {
        const last = rows[rows.length - 1];
        const free = room - last.length;
        if (piece.length <= free) { rows[rows.length - 1] = last + piece; piece = ""; }
        else if ((piece.length > room || last === lead) && free > 0) {
          rows[rows.length - 1] = last + piece.slice(0, free);
          piece = piece.slice(free);
        } else rows.push("");
      }
    });
    return rows.filter(row => row !== "");
  }

  /* Draw every edge this render draws, dimming those a pinned focus does not touch.
   * Logic: local edges first, then whatever a pin or every connection
   *   added, so a name-matched or wall edge sits on top at any shared point.
   * @param layout: this render's layout, carrying each edge's route (object)
   * @param edgeSet: this render's edges, from `_edges` (object)
   * @param focus: the pinned node or port id, or null (string or null)
   * @return: every `<path>` this render draws (string)
   */
  _drawEdges(layout, edgeSet, focus) {
    // under a pin only the focus's own edges stay at full strength -- the
    // edge-level counterpart of the node dim `_related` decides
    const dim = edge => !!focus && edge.s !== focus && edge.t !== focus;
    let g = "";
    edgeSet.local.forEach(edge => { g += this._drawEdge(layout, edge, false, dim(edge)); });
    edgeSet.visible.forEach(edge => {
      if (edgeSet.local.indexOf(edge) === -1) g += this._drawEdge(layout, edge, true, dim(edge));
    });
    return g;
  }

  /* Draw one edge's `<path>` on the route `_layout` gave it.
   * Logic: its kind sets the marker, the dash and, for a wall edge, the
   *   stroke width; the two flags add the cross and dim classes.
   * @param layout: this render's layout, carrying `routes` (object)
   * @param edge: {s, t, kind, w?} -- the edge's two node ids and its kind (object)
   * @param crossStyle: whether this edge is drawn only under a pin or every
   *   connection; adds the iv-edge-cross class (bool)
   * @param dim: whether a pinned focus elsewhere dims this edge; adds the
   *   iv-dim class (bool)
   * @return: the edge's `<path>` markup, or "" when either end has no box (string)
   */
  _drawEdge(layout, edge, crossStyle, dim) {
    const d = layout.routes.get(this._edgeKey(edge));
    if (!d) return "";
    const marker = edge.kind === "isa" ? "iv-tri" : edge.kind === "has" ? "iv-diamond" : "iv-arrow";
    // the diamond marks the HOLDER (the source), every other kind marks
    // its target -- isa's base, a build or call's callee, a wall's far end
    const markerAt = edge.kind === "has" ? "marker-start" : "marker-end";
    const dash = (edge.kind === "builds" || edge.kind === "named") ? ' stroke-dasharray="4 4"' : "";
    // a stylesheet rule (`.iv-edge{stroke-width:1.4}`) outranks a
    // presentation attribute, so a wall edge's per-edge width is set as an
    // inline style, which outranks the stylesheet rule
    const width = edge.kind === "wall" ? ' style="stroke-width:' + (edge.w || 1).toFixed(2) + '"' : "";
    return '<path d="' + d + '" class="iv-edge iv-edge-' + edge.kind +
      (crossStyle ? " iv-edge-cross" : "") + (dim ? " iv-dim" : "") +
      '" data-iv-s="' + escMarkup(edge.s) + '" data-iv-t="' + escMarkup(edge.t) +
      '" fill="none"' + dash + width + " " + markerAt + '="url(#' + marker + ')"/>';
  }

  /* The line under every render that counts what this state drew.
   * Logic: counts the drawn edges and those matched by name; under every
   *   connection, adds how many of the file's wall pairs were left undrawn.
   * @param edgeSet: this render's {visible, totalWallPairs, drawnWallPairs} (object)
   * @param showAll: whether every connection is being drawn (bool)
   * @return: the footer's markup (string)
   */
  _footer(edgeSet, showAll) {
    // `visible` is every local edge plus what a pin or every connection
    // added: the count on screen now, never the full set the file could draw
    const total = edgeSet.visible.length;
    const matchedShown = edgeSet.visible.filter(edge =>
      edge.kind === "builds" || edge.kind === "named").length;
    // one connection is spoken of alone: no "each", and "it is" or "it is not"
    // where several read "N of them"
    const matched = countWord(total,
      "it is " + countWord(matchedShown, "", "not ") + "matched by name",
      matchedShown + " of them matched by name");
    let line = countNoun(total, "connection", "connections") + " drawn, " +
      countWord(total, "", "each ") + "from this page's own data · " + matched;
    const left = edgeSet.totalWallPairs - edgeSet.drawnWallPairs;
    // "every connection" must mean every one, so that state names the pairs
    // the folder-port cap or an uncreditable grade kept off the canvas
    if (showAll && left > 0) {
      line += " · " + countNoun(left, "caller/callee pair", "caller/callee pairs") +
        " in this file's own data " + countWord(left, "is", "are") +
        " not drawn here (folder-port cap, or no single function to credit)";
    }
    return '<div class="iv-footer">' + line + "</div>";
  }

  /* The whole map's floor model for one file: its functions and methods, the
   * calls between two of them that this view draws inside the file, and the
   * calls that leave the file for another one.
   * Logic: builds the same node model `render` draws from and keeps its
   *   function and method chips as the floor's nodes, each with whether the
   *   scan traced the calls to it (a row held back for its name or kind, or
   *   too short to trace, is not), the word this view's own badge gives a
   *   row it did not trace, so the two views name one row's state alike,
   *   and, for a definition whose name another row speaks for, that row's
   *   line (`same_name_of`); then keeps, from the every-connection
   *   edge set, each call between two of those nodes -- a call `inside.by`
   *   recorded is scope-resolved and drawn solid, a call only a shape names
   *   is matched by name and drawn dashed. Module-level code, classes and the
   *   walls are not floor nodes, so a call to or from one of them is left
   *   out. Then counts, in call sites, each call `inside.by` recorded that
   *   no solid line stands for, by where it comes from: module-level code,
   *   a name more than one definition here answers to (a lookup by name
   *   cannot tell them apart, so `_edges` credits none of them), or a caller
   *   with no box on the floor; and, as calls to a name more than one
   *   definition here answers to, which end on no node, the bare calls a
   *   function's shape writes to such a name (from `_edges`) with the calls
   *   `inside.untied` holds, and apart from them the calls a shape writes
   *   on an object to such a name. Last, one stub per call edge leaving the
   *   file, from the same graded pairs the right wall draws: it starts at
   *   the function credited with the whole call when that function is on
   *   the floor, else at no node, and it is dashed where only attribute
   *   calls name the callee.
   * @param node: the file's own payload node (object)
   * @param nodeIndex: this file's index into data.nodes (number)
   * @return: {nodes: [{id, name, line, kind, traced, untracedWord,
   *   sameNameOf}], edges: [{s, t, dashed}], undrawn: {module, sameName,
   *   noBox, toSameName, toSameNameOnObject}, stubs: [{fileIdx, file, sites,
   *   s, dashed}]} -- `toSameName` the calls to a name defined more than
   *   once, `toSameNameOnObject` those written on an object; `s` and `t` are
   *   node ids, `s` null on a stub no one function is credited with;
   *   `dashed` true for a call matched by name only; `untracedWord` the
   *   badge's word for an untraced row ("too short", "not traced" or
   *   "ambiguous"), or null; `sameNameOf` the line of the row that speaks
   *   for the name, or null; `undrawn` the recorded in-file call sites with no solid line, by
   *   where they come from; `file` the callee file's id (object)
   */
  floorModel(node, nodeIndex) {
    const model = this._buildModel(node, nodeIndex, "shapes" in node, "objects" in node);
    const nodes = model.order.map(id => model.byId.get(id))
      .filter(entry => entry.kind === "fn")
      .map(entry => {
        const traced = !entry.row.untraced && !entry.row.short_name_min;
        return { id: entry.id, name: entry.name, line: entry.row.line,
          kind: entry.row.kind, traced,
          untracedWord: traced ? null : this._fnBadge(entry.row),
          sameNameOf: entry.row.same_name_of || null };
      });
    const onFloor = new Set(nodes.map(entry => entry.id));
    const edgeSet = this._edges(model, null, true);
    // a "builds" edge ends on a class card, so only "named" crosses to the floor
    const resolved = edgeSet.local.filter(edge => edge.kind === "call")
      .map(edge => ({ s: edge.s, t: edge.t, dashed: false }));
    const matched = edgeSet.crossOnly.filter(edge => edge.kind === "named")
      .map(edge => ({ s: edge.s, t: edge.t, dashed: true }));
    const edges = resolved.concat(matched)
      .filter(edge => onFloor.has(edge.s) && onFloor.has(edge.t));
    const undrawn = { module: 0, sameName: 0, noBox: 0, toSameName: edgeSet.sharedNameCalls,
      toSameNameOnObject: edgeSet.sharedNameObjectCalls };
    (node.fns || []).forEach(row => {
      if (!this._callable.has(row.kind) || !row.inside) return;
      // the in-file count's calls under a name no one definition answers to
      (row.inside.untied || []).forEach(pair => { undrawn.toSameName += pair[1]; });
      (row.inside.by || []).forEach(pair => {
        const callerName = pair[0], uses = pair[1];
        // every node the caller's name answers to; one floor node is a drawn line
        const ids = model.byName.get(callerName) || [];
        if (callerName === "<module>") undrawn.module += uses;
        else if (ids.length > 1) undrawn.sameName += uses;
        else if (!ids.length || !onFloor.has(ids[0])) undrawn.noBox += uses;
      });
    });
    const stubs = this._outboundPairs(model).map(pair => ({
      fileIdx: pair.fileIdx, file: this.data.nodes[pair.fileIdx].id, sites: pair.sites,
      s: onFloor.has(pair.sourceId) ? pair.sourceId : null, dashed: pair.grade === "m" }));
    return { nodes, edges, undrawn, stubs };
  }
}
