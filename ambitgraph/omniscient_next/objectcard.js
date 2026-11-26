/* ObjectCard — one object the scan read, said in a line and
   drawn as a card.

   THE ONE SECRET IT HIDES: how one object row (node.objects: a
   class, interface, type alias, enum or record, as
   object_schema.json records it) becomes the line that says what
   the object is made of, and the card that lists its members --
   and how a definition the scan recorded no object row for is
   drawn as a card that says so.

   A stateless namespace, the idiom charts.js uses: every answer is
   a pure function of what is handed in, so one object is said and
   drawn one way wherever a page puts it. A page that places cards
   itself sizes one first (measure, memberless), then draws it
   where it chose (draw), handing in the position and whatever
   classes and attributes its own drawing needs; nothing here reads
   the payload for them.

   TEXT FIT. Widths come from graph.js's one width model -- its
   module-scope textW, fit and wrapRows -- which is in scope here
   because graph.js is served before this file (see __init__.py's
   _MODULES). No second width model is declared here. Markup text
   goes through escape.js's escMarkup.

   PUBLIC SURFACE:
     ObjectCard.rowFor(node, row) -> the object row of one definition,
       or null
     ObjectCard.summary(objRow)   -> one plain-text line saying what the
       object is made of (unescaped)
     ObjectCard.render(objRow)    -> the object's card, every field, value
       and method listed, as one standalone <svg> sized to it
     ObjectCard.measure(objRow, width, capped) -> the card sized at that
       width, {w, h} readable; capped lists the first eight fields or
       values and counts the methods
     ObjectCard.memberless(defRow, read, width) -> the card of a definition
       with no object row, saying why it lists no members
     ObjectCard.draw(card, at)    -> a sized card's <g> at {x, y}, with
       at.cls added to its classes and at.attrs as its attributes */
"use strict";

const ObjectCard = (() => {

  // the card's width, in the drawing's own units
  const CARD_W = 520;
  // how tall one body row draws, and one title or decorator row
  const ROW_H = 18, TITLE_ROW_H = 16;
  // the size a card's title is drawn at (next_embed.css's .oc-card-title),
  // which its rows are wrapped to fit
  const TITLE_SIZE = 12.5;
  // how many values, and how many field names, the one-line summary names
  // before it counts the rest
  const LINE_VALUES = 8, LINE_FIELDS = 6;
  // how many fields or values a capped card lists before it counts the rest
  const CARD_CAP = 8;

  /* A count with its noun, singular exactly when the count is one. */
  function count(number, noun) {
    return number + " " + noun + (number === 1 ? "" : "s");
  }

  /* The object row the scan recorded for one definition of a file, or null.
   * Logic: matched by the definition's name AND its line, so a same-named
   *   pair in one file never borrows each other's structure. A record is a
   *   dict shape read off how code builds and reads it, so no definition
   *   owns one and none is matched.
   * @param node: the file's own payload node (object)
   * @param row: one node.fns row of that file (object)
   * @return: the matching object row, or null (object or null)
   */
  function rowFor(node, row) {
    return (node.objects || []).find(objRow => objRow.kind !== "record" &&
      objRow.def_line === row.line && objRow.name === row.name) || null;
  }

  /* One line saying what an object is made of, for the space under its name.
   * Logic: an object made of fixed values lists them, the first eight and a
   *   count of the rest; any other object names what it is built on (by
   *   builtOn's rule), then what it implements, then its fields (the first
   *   six names, an optional one marked "?") and its method count.
   * @param objRow: one object row (object)
   * @return: the line, plain text, unescaped (string)
   */
  function summary(objRow) {
    const values = objRow.values;
    if (values) {
      if (!values.length) {
        return objRow.kind === "enum" ? "declares no members" : "declares no values";
      }
      const extra = values.length - LINE_VALUES;
      return "one of " + values.slice(0, LINE_VALUES).join(" · ") +
        (extra > 0 ? " · +" + extra + " more" : "");
    }
    const parts = [];
    // the line has no other place to name a base, so it takes both halves
    const bases = builtOn(objRow, true);
    if (bases.length) parts.push("built on " + bases.join(", "));
    // what a class implements is its own part, never folded into its bases
    const interfaces = objRow.implements || [];
    if (interfaces.length) parts.push("implements " + interfaces.join(", "));
    const fields = objRow.fields || [];
    if (fields.length) {
      // the first names, each optional one marked as TypeScript writes it
      const names = fields.slice(0, LINE_FIELDS).map(field => field.name + (field.optional ? "?" : ""));
      const extra = fields.length - LINE_FIELDS;
      parts.push(count(fields.length, "field") + ": " + names.join(", ") +
        (extra > 0 ? ", +" + extra + " more" : ""));
    }
    const methods = objRow.methods || [];
    if (methods.length) parts.push(count(methods.length, "method"));
    return parts.length ? parts.join(" · ") : "declares no fields or methods";
  }

  /* The bases an object is built on, by the one rule the line and the card share.
   * Logic: where the scan measured no relations for the row's language (the
   *   row carries no `bases_resolved`), `bases` as written. Where it did, it
   *   walks `bases` in the order the source wrote them: a base the scan could
   *   not resolve (listed in `bases_unresolved`) stays as written, and is kept
   *   only when asked; every other base takes the next resolved name, which
   *   the scan records in that same written order. The summary line takes
   *   both kinds; the card takes the resolved ones only, since it names the
   *   unresolved bases on a row of their own.
   * @param objRow: one object row (object)
   * @param withUnresolved: keep the bases the scan could not resolve (bool)
   * @return: the base names, in the order the source wrote them (array of string)
   */
  function builtOn(objRow, withUnresolved) {
    const written = objRow.bases || [];
    if (!("bases_resolved" in objRow)) return written;
    const outside = objRow.bases_unresolved || [];
    const resolved = (objRow.bases_resolved || []).map(base => base.name);
    const names = [];
    let next = 0;
    for (const base of written) {
      if (!outside.includes(base)) names.push(resolved[next++]);
      else if (withUnresolved) names.push(base);
    }
    return names;
  }

  /* One object row drawn as a card on its own, for a page to place anywhere.
   * Logic: sizes the card, then wraps its drawing in an <svg> exactly as
   *   large, which a page may shrink to fit its column but never stretches.
   * @param objRow: the object row to draw (object)
   * @return: one <svg> sized to the card (string)
   */
  function render(objRow) {
    const card = measure(objRow, CARD_W, false);
    // the card sits one unit in from the drawing's edge so its border is not clipped
    const w = card.w + 2, h = card.h + 2;
    // the max-width is a number computed here, never payload text, so the
    // style value cannot be hostile
    return '<svg class="oc-solo" viewBox="0 0 ' + w + " " + h + '" style="max-width:' + w +
      'px" role="img" aria-label="' + escMarkup(card.heading) + '">' +
      draw(card, { x: 1, y: 1 }) + "</svg>";
  }

  /* The card's heading: its kind and its name, as in "class Store". A
   * record's name is its field list as the engine spells it, so a record's
   * heading reads "record {name, value}". */
  function heading(objRow) {
    return objRow.kind + " " + objRow.name;
  }

  /* One object row's card, sized at a given width, for a caller to place.
   * @param objRow: the object row to draw (object)
   * @param width: the card's width, in the drawing's own units (number)
   * @param capped: list the first eight fields or values and count the
   *   methods, rather than listing every member (bool)
   * @return: the sized card, {w, h} readable, for draw (object)
   */
  function measure(objRow, width, capped) {
    return sized(heading(objRow), objRow.decorators || [], cardRows(objRow, width, capped),
      width, objRow.kind === "record");
  }

  /* The card of a definition the scan recorded no object row for, sized at a
   * given width: its kind and name, then the one sentence saying why it lists
   * no members.
   * @param defRow: the definition's own node.fns row (object)
   * @param read: whether the scan reads members for this file's language at
   *   all -- a definition there was read and recorded nothing, one elsewhere
   *   was never read (bool)
   * @param width: the card's width, in the drawing's own units (number)
   * @return: the sized card, {w, h} readable, for draw (object)
   */
  function memberless(defRow, read, width) {
    const sentence = read ? "The scan recorded no members for this " + defRow.kind + "."
      : "The scan does not read this " + defRow.kind + "'s members yet.";
    return sized(defRow.kind + " " + defRow.name, [],
      [textRow("oc-dim-text", 10.5, sentence, width)], width, false);
  }

  /* A card's size from what it draws.
   * Logic: wraps the heading and sizes the decorator line, then counts the
   *   body rows -- the same list draw walks -- so the card is never shorter
   *   or taller than what is drawn in it.
   * @param head: the card's heading (string)
   * @param decorators: the object's decorators, drawn on one line (array)
   * @param rows: the body rows, from cardRows or one sentence row (array)
   * @param width: the card's width (number)
   * @param record: whether the card draws a record (bool)
   * @return: {w, h, heading, title, decorators, rows, record} (object)
   */
  function sized(head, decorators, rows, width, record) {
    const title = wrapRows(head, width - 20, TITLE_SIZE);
    const header = 30 + (decorators.length ? TITLE_ROW_H : 0) + (title.length - 1) * TITLE_ROW_H;
    // a field row is one row tall, a wrapped row one per line it wraps to
    const lines = rows.reduce((sum, row) => sum + (row.wrap ? row.wrap.length : 1), 0);
    return { w: width, h: header + lines * ROW_H + 14, heading: head, title, decorators,
      rows, record };
  }

  /* A text row of a card, written out whole over as many lines as it needs.
   * @param cls: the row's class (string)
   * @param size: the font size its class draws at (number)
   * @param text: the row's text (string)
   * @param width: the card's width (number)
   * @return: {wrap: lines, cls} (object)
   */
  function textRow(cls, size, text, width) {
    return { wrap: wrapRows(text, width - 20, size), cls };
  }

  /* The rows a card draws under its title, in drawing order.
   * Logic: a record lists its fields as the scan saw them and counts how
   *   often it is built and read; an object made of values lists them and
   *   counts them; any other object names what it is built on and what it
   *   implements, lists its fields, what it inherits and its bases outside
   *   the scanned code, then its methods. A capped card lists the first
   *   eight fields or values with a line counting the rest, and counts the
   *   methods instead of listing them; nothing else is ever cut.
   * @param objRow: the object row (object)
   * @param width: the card's width (number)
   * @param capped: whether the card is capped (bool)
   * @return: one entry per row -- {field: [name, type]} or
   *   {wrap: lines, cls, indent} (array)
   */
  function cardRows(objRow, width, capped) {
    const rows = [];
    const line = (cls, size, text) => textRow(cls, size, text, width);
    // how many fields or values the card lists
    const cap = capped ? CARD_CAP : Infinity;
    // the line saying how many of a list the cap left out, when it left any
    const more = (total, noun) => {
      if (total > cap) rows.push(line("oc-more", 10.5, "+" + count(total - cap, "more " + noun)));
    };
    if (objRow.kind === "record") {
      const fields = objRow.fields || [];
      // a field's kind only where every place that builds the record agrees
      // on one; none is claimed otherwise
      fields.slice(0, cap).forEach(field => rows.push({ field: [field.name, field.seen_as || ""] }));
      more(fields.length, "field");
      rows.push(line("oc-badge", 9.5,
        "built ×" + (objRow.built || 0) + " · read ×" + (objRow.read_at || 0)));
      return rows;
    }
    if (objRow.values) {
      const noun = objRow.kind === "enum" ? "member" : "value";
      // each value written out whole, in the monospaced ink a member's name
      // is drawn in (a field row's two classes)
      objRow.values.slice(0, cap).forEach(value => rows.push(line("oc-field oc-mono", 11, value)));
      more(objRow.values.length, noun);
      rows.push(line("oc-badge", 9.5,
        count(objRow.values.length, objRow.kind === "enum" ? "member" : "allowed value")));
      return rows;
    }
    // the resolved half only: the bases outside the scanned code are named below
    const bases = builtOn(objRow, false);
    if (bases.length) rows.push(line("oc-more", 10.5, "built on " + bases.join(", ")));
    // what a class implements is its own row, never folded into what it is built on
    const interfaces = objRow.implements || [];
    if (interfaces.length) rows.push(line("oc-more", 10.5, "implements " + interfaces.join(", ")));
    const fields = objRow.fields || [];
    fields.slice(0, cap).forEach(field => {
      const name = memberName(field, field.name) + (field.optional ? "?" : "");
      const type = field.type || "";
      // a type wider than the room beside its name moves onto its own
      // indented lines under the name rather than being cut
      if (textW(type, 11, true) > width - textW(name, 11, true) - 60) {
        rows.push({ field: [name, ""] });
        rows.push({ wrap: wrapRows(type, width - 40, 11), cls: "oc-dim-text", indent: 20 });
      } else rows.push({ field: [name, type] });
    });
    more(fields.length, "field");
    const inherits = objRow.inherits || [];
    if (inherits.length) {
      rows.push(line("oc-more", 10.5, "+" + inherits.length + " inherited: " + inherits.join(", ")));
    }
    const outside = objRow.bases_unresolved || [];
    if (outside.length) {
      rows.push(line("oc-outside", 10, "outside the scanned code: " + outside.join(", ")));
    }
    const methods = objRow.methods || [];
    if (!methods.length) rows.push(line("oc-dim-text", 10.5, "declares no methods"));
    else if (capped) rows.push(line("oc-badge", 9.5, count(methods.length, "method")));
    // a method's signature exactly as the scan recorded it, an accessor's
    // "get"/"set" included; where none was recorded, its name with the word
    // "method" in the type's place, never an invented parameter list -- led
    // by its access word either way
    else methods.forEach(method => rows.push(method.signature
      ? line("oc-method", 11, memberName(method, method.signature))
      : { field: [memberName(method, method.name), "method"] }));
    return rows;
  }

  /* A member's name as the card shows it: a private or protected member of a
   * TypeScript or JavaScript object says so, since its access is part of what
   * the object offers; a Python name already carries its access in its spelling.
   * @param member: one field or method entry of an object row (object)
   * @param name: the text to show for it (string)
   * @return: the name, led by its access word when restricted (string)
   */
  function memberName(member, name) {
    const restricted = member.visibility === "private" || member.visibility === "protected";
    // only a TypeScript or JavaScript member carries `optional`
    return restricted && "optional" in member ? member.visibility + " " + name : name;
  }

  /* A wrapped title's rows as the text each <tspan> carries, so the rows read
   * together are the heading exactly.
   * Logic: walks the heading alongside its rows; a row whose break falls on
   *   one of the heading's spaces keeps that space, a row broken inside a
   *   word keeps none.
   * @param text: the heading the rows were wrapped from (string)
   * @param rows: its wrapped rows, from wrapRows (array of string)
   * @return: one text per row (array of string)
   */
  function titleTexts(text, rows) {
    let at = 0;
    return rows.map(row => {
      at += row.length;
      // the break is a space of the heading's own: give it back to this row
      if (text[at] !== " ") return row;
      at += 1;
      return row + " ";
    });
  }

  /* One sized card's drawing at a place its caller chose: its border, its
   * title, its decorators, then its rows.
   * Logic: the card's own classes come first, then the caller's; the
   *   caller's attributes follow in the order given, every value escaped.
   * @param card: the sized card, from measure or memberless (object)
   * @param at: {x, y} of the card's top-left corner, with optional `cls`
   *   (classes added to the card's own) and `attrs` (attribute name to
   *   value) (object)
   * @return: the card's <g> (string)
   */
  function draw(card, at) {
    const esc = escMarkup, left = at.x + 10;
    const attrs = at.attrs || {};
    let g = '<g class="oc-card' + (card.record ? " oc-record" : "") +
      (at.cls ? " " + esc(at.cls) : "") + '"' +
      Object.keys(attrs).map(name => " " + name + '="' + esc(String(attrs[name])) + '"').join("") +
      ">" +
      '<rect x="' + at.x + '" y="' + at.y + '" width="' + card.w + '" height="' + card.h +
      '" rx="8"/>';
    // one <text> with a <tspan> per title row, so the element's own text is
    // the heading whole
    g += '<text x="' + left + '" y="' + (at.y + 20) + '" class="oc-card-title">' +
      titleTexts(card.heading, card.title).map((text, i) => '<tspan x="' + left + '" dy="' +
        (i ? TITLE_ROW_H : 0) + '">' + esc(text) + "</tspan>").join("") + "</text>";
    let y = at.y + 34 + (card.title.length - 1) * TITLE_ROW_H;
    if (card.decorators.length) {
      g += '<text x="' + left + '" y="' + y + '" class="oc-dec">' +
        esc(fit("@" + card.decorators.join(" @"), card.w - 20, 10, true)) + "</text>";
      y += TITLE_ROW_H;
    }
    card.rows.forEach(row => {
      if (row.field) {
        g += fieldRow(left, y, row.field[0], row.field[1]);
        y += ROW_H;
        return;
      }
      // a wrapped row: one <text> per line, each a full row tall
      row.wrap.forEach(text => {
        g += '<text x="' + (left + (row.indent || 0)) + '" y="' + y + '" class="' + row.cls +
          '">' + esc(text) + "</text>";
        y += ROW_H;
      });
    });
    return g + "</g>";
  }

  /* One name-and-type row of a card. The type always fits beside the name:
   * cardRows moves one that would not onto lines of its own.
   * @param x: the row's left edge (number)
   * @param y: the row's baseline (number)
   * @param name: the member's name as the card shows it (string)
   * @param type: its type, or "" when the row has none (string)
   * @return: one <text> row (string)
   */
  function fieldRow(x, y, name, type) {
    return '<text x="' + x + '" y="' + y + '" class="oc-field">' +
      '<tspan class="oc-mono">' + escMarkup(name) + '</tspan><tspan class="oc-dim-text" dx="8">' +
      escMarkup(type) + "</tspan></text>";
  }

  return { rowFor, summary, render, measure, memberless, draw };
})();
