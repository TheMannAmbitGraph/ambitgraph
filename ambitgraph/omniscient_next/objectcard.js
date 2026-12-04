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
     ObjectCard.measure(objRow, width, capped, options) -> the card sized
       at that width, {w, h} readable; capped lists the first eight fields
       or values and counts the methods; options.delta draws a subclass's
       dispositions (what it inherits, overrides, adds and declines) in
       place of its inherited line, and options.outside names the bases
       outside the scanned code up its chain
     ObjectCard.hasDelta(objRow)  -> whether options.delta draws that
       row's dispositions, so a page keys what explains them on the
       same test the card draws them by
     ObjectCard.recordCounts(objRow) -> how often a record is built and
       read, the phrase its card's badge prints, for a page listing it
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
      parts.push(countNoun(fields.length, "field", "fields") + ": " + names.join(", ") +
        (extra > 0 ? ", +" + extra + " more" : ""));
    }
    const methods = objRow.methods || [];
    if (methods.length) parts.push(countNoun(methods.length, "method", "methods"));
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
   * @param options: optional; {delta: draw a subclass's dispositions (bool),
   *   outside: the bases outside the scanned code up its chain, each
   *   {name, via} (array)} (object)
   * @return: the sized card, {w, h} readable, for draw (object)
   */
  function measure(objRow, width, capped, options) {
    // size the card from its heading, decorators and member rows; a record is sized as a record
    return sized(heading(objRow), objRow.decorators || [],
      cardRows(objRow, width, capped, options || {}), width, objRow.kind === "record");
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
   *   counts them; any other object names what it is built on (a base with
   *   its file where the card names two different classes of its name) and
   *   what it implements, lists its fields, what it inherits (or, asked for its
   *   delta and built on a resolved base, its four dispositions) and its
   *   bases outside the scanned code, then its methods. A capped card lists
   *   the first eight fields or values with a line counting the rest, and
   *   counts the methods instead of listing them; nothing else is ever cut. A
   *   member whose name or type is wider than the card wraps inside it
   *   (memberRows).
   * @param objRow: the object row (object)
   * @param width: the card's width (number)
   * @param capped: whether the card is capped (bool)
   * @param options: {delta, outside}, as measure takes them (object)
   * @return: one entry per row -- {field: [name, type]} or
   *   {wrap: lines, cls, indent} (array)
   */
  function cardRows(objRow, width, capped, options) {
    const rows = [];
    const line = (cls, size, text) => textRow(cls, size, text, width);
    // how many fields or values the card lists
    const cap = capped ? CARD_CAP : Infinity;
    // the line saying how many of a list the cap left out, when it left any
    const more = (total, one, many) => {
      if (total > cap) {
        rows.push(line("oc-more", 10.5, "+" + countNoun(total - cap, "more " + one, "more " + many)));
      }
    };
    if (objRow.kind === "record") {
      const fields = objRow.fields || [];
      // a field's kind only where every place that builds the record agrees
      // on one; none is claimed otherwise
      fields.slice(0, cap).forEach(field => rows.push(...memberRows(field.name, field.seen_as || "", width)));
      more(fields.length, "field", "fields");
      rows.push(line("oc-badge", 9.5, recordCounts(objRow)));
      return rows;
    }
    if (objRow.values) {
      const enumeration = objRow.kind === "enum";
      // each value written out whole, in the monospaced ink a member's name
      // is drawn in (a field row's two classes)
      objRow.values.slice(0, cap).forEach(value => rows.push(line("oc-field oc-mono", 11, value)));
      more(objRow.values.length, ...(enumeration ? ["member", "members"] : ["value", "values"]));
      rows.push(line("oc-badge", 9.5, countNoun(objRow.values.length,
        ...(enumeration ? ["member", "members"] : ["allowed value", "allowed values"]))));
      return rows;
    }
    // a subclass's dispositions take the inherited line's place when asked for and measured
    const delta = options.delta && hasDelta(objRow);
    const resolved = objRow.bases_resolved || [];
    // the file words for a base name, counting every base the card names: those it is built
    // on, and the bases its drawn overrides name
    const fileOf = sameNameFiles(resolved.concat(delta ? keptOverrides(objRow).map(entry =>
      ({ name: entry.from, unit: entry.unit })) : []));
    // the resolved half only: the bases outside the scanned code are named below; each base
    // in the written order builtOn keeps, with its file where another base shares its name
    const bases = builtOn(objRow, false).map((name, i) => name + fileOf(name, (resolved[i] || {}).unit));
    if (bases.length) rows.push(line("oc-more", 10.5, "built on " + bases.join(", ")));
    // what a class implements is its own row, never folded into what it is built on
    const interfaces = objRow.implements || [];
    if (interfaces.length) rows.push(line("oc-more", 10.5, "implements " + interfaces.join(", ")));
    const fields = objRow.fields || [];
    // each field by its access word, its name and its optional mark, then its type
    fields.slice(0, cap).forEach(field => rows.push(...memberRows(
      memberName(field, field.name) + (field.optional ? "?" : ""), field.type || "", width)));
    more(fields.length, "field", "fields");
    // a subclass's dispositions take the inherited line's place, never sit beside it
    if (delta) {
      rows.push(...deltaRows(objRow, width, capped, options.outside, fileOf));
    } else {
      const inherits = objRow.inherits || [];
      if (inherits.length) {
        rows.push(line("oc-more", 10.5, "+" + inherits.length + " inherited: " + inherits.join(", ")));
      }
    }
    const outside = objRow.bases_unresolved || [];
    if (outside.length) {
      rows.push(line("oc-outside", 10, "outside the scanned code: " + outside.join(", ")));
    }
    const methods = objRow.methods || [];
    if (!methods.length) rows.push(line("oc-dim-text", 10.5, "declares no methods"));
    else if (capped) rows.push(line("oc-badge", 9.5, countNoun(methods.length, "method", "methods")));
    // a method's signature exactly as the scan recorded it, an accessor's
    // "get"/"set" included; where none was recorded, its name with the word
    // "method" in the type's place, never an invented parameter list -- led
    // by its access word either way
    else methods.forEach(method => rows.push(...(method.signature
      ? [line("oc-method", 11, memberName(method, method.signature))]
      : memberRows(memberName(method, method.name), "method", width))));
    return rows;
  }

  /* One member's rows: its name and its type, drawn so neither runs past the
   * card's edge and no row is drawn empty.
   * Logic: name and type share one row where both fit beside each other.
   *   Otherwise the name takes a row of its own -- wrapped over as many rows as
   *   it needs, as any long text on a card is, where it is wider than the card
   *   -- and the type, where the member has one, moves onto indented rows under
   *   it rather than being cut.
   * @param name: the member's name as the card shows it (string)
   * @param type: its type, or a record field's kind; "" when it has none (string)
   * @param width: the card's width (number)
   * @return: the rows, {field: [name, type]} or {wrap, cls, indent} (array)
   */
  function memberRows(name, type, width) {
    // the room beside the name: the card less both margins, the name, and the gap a type keeps
    if (textW(type, 11, true) <= width - textW(name, 11, true) - 60) return [{ field: [name, type] }];
    // a name the card's inner width holds stays a name row; a longer one wraps in the name's own ink
    const rows = [textW(name, 11, true) <= width - 20 ? { field: [name, ""] }
      : textRow("oc-field oc-mono", 11, name, width)];
    if (type) rows.push({ wrap: wrapRows(type, width - 40, 11), cls: "oc-dim-text", indent: 20 });
    return rows;
  }

  /* How often a record is built and read, as one phrase every page prints alike.
   * Logic: each count the row carries is printed with its number, the reader
   *   count marked an upper bound per shape; a count the row does not carry was
   *   never measured, so it is said to be not recorded rather than printed as 0.
   * @param objRow: a record row (object)
   * @return: e.g. "built ×2 · read ×3 at most", or "built and read counts not
   *   recorded" (string)
   */
  function recordCounts(objRow) {
    // a count is measured only where the row carries a number for it
    const measured = key => typeof objRow[key] === "number";
    if (!measured("built") && !measured("read_at")) return "built and read counts not recorded";
    return (measured("built") ? "built ×" + objRow.built : "built count not recorded") + " · " +
      (measured("read_at") ? "read ×" + objRow.read_at + " at most" : "read count not recorded");
  }

  /* Whether a row carries a subclass's dispositions to draw: it is built on a
   * resolved base, and the scan wrote its inherits, overrides and declines
   * lists. A list the row does not carry was never measured, so a row
   * missing any of the three draws no delta at all rather than a "none" the
   * scan never wrote; a missing adds list is the cut chain's mark, not a gap.
   * @param objRow: an object row (object)
   * @return: true when the delta is drawn for it (bool)
   */
  function hasDelta(objRow) {
    return (objRow.bases_resolved || []).length > 0 &&
      ["inherits", "overrides", "declines"].every(kind => Array.isArray(objRow[kind]));
  }

  /* A subclass's four dispositions as card rows, each read off the measured
   * row and nothing else.
   * Logic: inherits, overrides, adds, declines, in that order, each its word
   *   then its names, or "none" where the scan measured an empty list. A
   *   declined member is a redefinition too, so it is listed once, under
   *   declines, and left out of overrides. An override names the base it came
   *   from, a field marked as a field; where the card names two different
   *   bases of one class name, on its built-on line or here, each also names
   *   the file its base is in (fileOf), so the two never read alike. The chain
   *   is cut when the row carries
   *   no `adds` key, or when the caller found a base outside the scanned code
   *   on it or above it -- that proof outranks an adds list an older engine
   *   wrote on every row. On a cut chain the adds row is the sentence saying
   *   what it adds is unknown, and each other list covers the scanned part of
   *   the chain only: an empty one reads "none in the scanned code", since the
   *   base outside was never read and may hold what the list would name. A
   *   capped card names the first eight of each list and counts the rest. A
   *   list wraps only between its entries, so "name ← Base" is never broken at
   *   its arrow.
   * @param objRow: an object row hasDelta accepts (object)
   * @param width: the card's width (number)
   * @param capped: whether the card is capped (bool)
   * @param outside: the bases outside the scanned code up the row's chain,
   *   each {name, via}, via null for the row's own base (array or undefined)
   * @param fileOf: the file words for a base, from sameNameFiles (function)
   * @return: the rows, each {wrap, cls} (array)
   */
  function deltaRows(objRow, width, capped, outside, fileOf) {
    const declined = objRow.declines;
    const cap = capped ? CARD_CAP : Infinity;
    // cut: the producer left out the adds key, or a base outside the scanned code was found on the chain
    const cut = !("adds" in objRow) || (outside || []).length > 0;
    // the words for an empty list: a measured zero on a whole chain, the scanned part's zero on a cut one
    const empty = cut ? "none in the scanned code" : "none";
    /* One disposition's row: its word, then its names, the rest counted past the cap.
     * @param kind: the disposition's word, e.g. "inherits" or "adds" (string)
     * @param names: the member names to list; empty reads the `empty` words (array)
     * @return: the row, {wrap, cls} (object)
     */
    const dispositionRow = (kind, names) => {
      const cls = "oc-delta oc-delta-" + kind;
      if (!names.length) return textRow(cls, 10.5, kind + ": " + empty, width);
      // the names the cap keeps, then the count of the rest as one more entry
      const entries = names.slice(0, cap).concat(names.length > cap ? ["+" + (names.length - cap) + " more"] : []);
      return { wrap: wrapEntries(kind + ":", entries, width - 20, 10.5), cls };
    };
    // "name ← Base", a field marked as one, and the base's file where the card names two bases of its name
    const overridden = keptOverrides(objRow).map(entry =>
      ("field" in entry ? entry.field + " (field)" : entry.method) + " ← " + entry.from +
      fileOf(entry.from, entry.unit));
    return [
      dispositionRow("inherits", objRow.inherits),
      dispositionRow("overrides", overridden),
      cut ? textRow("oc-delta oc-delta-unknown", 10.5, unknownAdds(outside), width)
        : dispositionRow("adds", objRow.adds),
      dispositionRow("declines", declined)];
  }

  /* A subclass's overrides as its overrides row lists them: every
   * redefinition but the declined ones, which the declines row lists instead.
   * @param objRow: an object row hasDelta accepts (object)
   * @return: its override entries, {method|field, from, unit} (array)
   */
  function keptOverrides(objRow) {
    // the member each entry redefines, by the key naming its kind
    return objRow.overrides.filter(entry =>
      !objRow.declines.includes("field" in entry ? entry.field : entry.method));
  }

  /* The words naming a base's file, said only where one card names two
   * different classes of one name, so the two never read alike; a name the
   * card gives one class carries none.
   * @param named: every base the card names, each {name, unit} (array)
   * @return: a function of a base's name and file giving " (<file>)" or ""
   *   (function)
   */
  function sameNameFiles(named) {
    // per base name, the files the card's bases of that name are in
    const filesOf = new Map();
    named.forEach(base => filesOf.set(base.name, (filesOf.get(base.name) || new Set()).add(base.unit)));
    return (name, unit) => unit && (filesOf.get(name) || new Set()).size > 1 ? " (" + unit + ")" : "";
  }

  /* A list's rows, broken only between its entries.
   * Logic: the head word, then each entry with a comma after every one but the
   *   last, packed greedily into rows no wider than `room`; an entry that does
   *   not fit where the row stands starts the next row whole, so a space inside
   *   an entry, as in "name ← Base", is never where a row ends. An entry wider
   *   than a whole row is wrapped on its own by wrapLongEntry, so every
   *   character is still drawn and an arrow still leads its base.
   * @param head: the word the first row starts with, e.g. "overrides:" (string)
   * @param entries: the list's entries, in order (array of string)
   * @param room: the widest a row may draw (number)
   * @param size: the font size the width is estimated at (number)
   * @return: the rows (array of string)
   */
  function wrapEntries(head, entries, room, size) {
    const rows = [head];
    entries.forEach((entry, i) => {
      // the entry as it is written in the list, a comma after all but the last
      const written = entry + (i < entries.length - 1 ? "," : "");
      const last = rows[rows.length - 1];
      if (textW(last + " " + written, size, true) <= room) rows[rows.length - 1] = last + " " + written;
      else if (textW(written, size, true) <= room) rows.push(written);
      else rows.push(...wrapLongEntry(written, room, size));
    });
    return rows;
  }

  /* One list entry wider than a whole row, over rows of its own.
   * Logic: an override's "name ← Base" is split before its arrow: the name
   *   wraps over its own rows, and the arrow begins the row carrying the
   *   base's first piece, so it is never left at a row's end or alone at its
   *   start; the base's rows are narrowed by the arrow's width so every one
   *   fits. Any other entry wraps as any long text on a card does.
   * @param entry: the entry as the list writes it, its comma included (string)
   * @param room: the widest a row may draw (number)
   * @param size: the font size the width is estimated at (number)
   * @return: the rows (array of string)
   */
  function wrapLongEntry(entry, room, size) {
    const arrow = " ← ";
    const at = entry.indexOf(arrow);
    if (at < 0) return wrapRows(entry, room, size);
    // the base and what follows it, wrapped into the room the leading "← " leaves
    const base = wrapRows(entry.slice(at + arrow.length), room - textW("← ", size, true), size);
    return wrapRows(entry.slice(0, at), room, size).concat(["← " + base[0]], base.slice(1));
  }

  /* The sentence a subclass shows in place of its adds list when a base on
   * it or above it is outside the scanned code, naming that base where the
   * caller found it.
   * @param outside: each {name, via}, via null for the row's own base
   *   (array or undefined)
   * @return: the sentence, plain text (string)
   */
  function unknownAdds(outside) {
    const tail = " outside the scanned code and may declare its members.";
    if (!outside || !outside.length) return "What it adds is unknown: a base up its chain is" + tail;
    // each base by name, with the class it is a base of when that is another class
    const named = outside.map(base => base.name + (base.via ? ", a base of " + base.via + "," : ""));
    // the sentence: the named bases joined by "; ", then "is" or "are", then the shared tail
    return "What it adds is unknown: " + named.join("; ") + countWord(outside.length, " is", " are") + tail;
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

  return { rowFor, summary, render, measure, hasDelta, recordCounts, memberless, draw };
})();
