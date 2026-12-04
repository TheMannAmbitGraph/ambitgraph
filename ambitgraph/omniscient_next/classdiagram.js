/* ClassDiagram — the Design view: a codebase drawn as its
   classes, in the notation of the design books.

   Its index is the codebase's folders as a tree a reader walks
   down, each level listing its own files' classes ranked by the
   relations the scan resolved. A class opens into its diagram:
   the class in the middle, what it is built on above it, what is
   built on it below, the classes its fields hold to its right and
   the classes whose fields hold it to its left. A hollow triangle
   points at a base; a plain arrow points at a held class,
   labelled with the field's name and `1` or `*`.

   THE ONE SECRET IT HIDES: how a set of object rows becomes a
   folder tree and a laid-out class diagram -- which rows are
   classes, how each relation's far end is found through the
   identity the scan resolved, which neighbours one diagram draws
   and which it only counts, where each box sits and how each
   arrow runs.

   HONESTY.
   * An arrow joins two boxes only through an identity the scan
     resolved: a base or a subclass by its {name, unit, def_line};
     a held class by its {class, unit}, and only where exactly one
     object row of that file answers to the name. No class is ever
     looked up by name across the codebase. A far end that cannot
     be placed draws no arrow and is named under the drawing -- on
     the holder's diagram and on the diagram of every row that
     answers to the name, which is never counted as having none.
   * A file whose relations were not measured (its node carries no
     `objects_relations`) is never counted as having none: its
     classes sit under their own head, a diagram centred on one
     says its inheritance is not resolved, and what it is built on
     is shown on its card as written. A measured class whose field
     holds it still draws that arrow.
   * Nothing is dropped silently: a neighbourhood larger than one
     drawing draws the nearest ring and counts the rest.

   ONE CARD. Every box is ObjectCard's capped card, sized by
   ObjectCard.measure with the delta option -- so a subclass's box
   also says what it inherits, overrides, adds and declines, and a
   box whose chain reaches outside the scanned code names the base
   it reaches -- and drawn by ObjectCard.draw with this view's
   classes and attributes handed in. This module draws only the
   arrows, their labels, the ring around the centred class, each
   box's file link and the counts. Text widths come from graph.js's
   textW and fit, never from a live DOM measurement; escape.js,
   graph.js and objectcard.js are served before this module (see
   __init__.py's _MODULES).

   PUBLIC SURFACE:
     new ClassDiagram(containerEl, data)
     .onOpenLibrary = (fileId) => {}     a box's file link
     .cardWidth                          the width every box is drawn at
     .count()                            how many rows the index lists
     .home()                             the index, its folders as the
                                         reader left them
     .openClass(fileId, defLine, name)   one class's diagram -> true;
                                         false, the pane untouched, when
                                         no listed row has that identity
     .destroy() */
"use strict";

/* The words a count of each listed kind is written with, one and many: the
   kinds the object scans give a class-like row (objects.py and jsobjects.py),
   records apart, which are listed under their own head. */
const CLASS_KIND_NOUNS = {
  class: ["class", "classes"],
  interface: ["interface", "interfaces"],
  type: ["type", "types"],
  enum: ["enum", "enums"],
  record: ["record", "records"],
};

class ClassDiagram {
  /* Bind the view to its pane and the page's payload; resolve every
   * relation once, through identities only, and build the folder tree.
   * @param container: the pane element the view draws into (Element)
   * @param data: the page's whole payload (object)
   */
  constructor(container, data) {
    this.container = container;
    this.data = data;
    this.onOpenLibrary = null;
    // narrow enough that a holder, the class and what it holds sit side by
    // side on one screen, wide enough for a field's name and most of its type
    this.cardWidth = 300;
    // the centred entry, or null while the index is drawn
    this._focus = null;
    // the folders a reader has opened, by full path, kept for the page's life
    this._unfolded = new Set();
    this._buildIndex();
    this._tree = this._settle(this._folders());
    container.addEventListener("keydown", event => this._keydown(event));
    container.addEventListener("click", event => this._click(event));
  }

  /* How many rows the index lists, whatever is folded.
   * @return: the count of classes, interfaces, types and enums (number)
   */
  count() {
    return this._entries.length;
  }

  /* Draw the index, every folder as open or folded as the reader left it. */
  home() {
    this._focus = null;
    this._render(false);
  }

  /* Draw one class's diagram, or one inferred record's page, found by the identity the scan gave it.
   * @param fileId: the file's uid, the row's `unit` (string)
   * @param defLine: the line the class is defined on (number)
   * @param name: the class's name (string)
   * @return: true when a listed row has that identity and is now drawn;
   *   false, with the pane left as it was, when none has (bool)
   */
  openClass(fileId, defLine, name) {
    // an entry's key: file, definition line, name
    const key = fileId + ":" + Number(defLine) + ":" + name;
    const entry = this._byKey.get(key) || this._recordsByKey.get(key);
    if (!entry) return false;
    this._open(entry);
    return true;
  }

  /* Empty the pane. */
  destroy() {
    this.container.innerHTML = "";
  }

  /* ---- the model: every listed row and its resolved relations ---- */

  /* Build the index's entries and resolve their relations.
   * Logic: lists every non-record object row; in a measured file, resolves bases and
   *   subclasses by full identity and held classes by {class, unit} where exactly one
   *   row answers, keeping every far end it cannot place; then totals each entry.
   */
  _buildIndex() {
    this._entries = [];
    this._byKey = new Map();
    // the inferred records, listed apart from the classes and found by the same kind of key
    this._records = [];
    this._recordsByKey = new Map();
    const rowsNamed = new Map();    // file + name -> how many object rows answer to it
    const entriesNamed = new Map(); // file + name -> the listed entries answering to it
    this.data.nodes.forEach(node => {
      // relations are measured per file: their counts ride only where they were
      const measured = "objects_relations" in node;
      (node.objects || []).forEach(row => {
        const unit = row.unit || node.id;
        // file and name joined by a character neither can hold
        const nameKey = unit + "\u0000" + row.name;
        rowsNamed.set(nameKey, (rowsNamed.get(nameKey) || 0) + 1);
        // a record is a shape read off how code builds it, not a class: listed under
        // its own head and opened on its own page, never among the classes or their counts
        if (row.kind === "record") {
          const record = { index: this._records.length, node, row, unit, record: true,
            key: unit + ":" + row.def_line + ":" + row.name };
          this._records.push(record);
          this._recordsByKey.set(record.key, record);
          return;
        }
        // namedBy: the fields elsewhere naming this row's class where the
        // name could not be placed, so no arrow reaches it
        const entry = { index: this._entries.length, node, row, unit, measured,
          key: unit + ":" + row.def_line + ":" + row.name, total: 0,
          bases: [], subclasses: [], holds: [], heldBy: [], unplaced: [], namedBy: [] };
        this._entries.push(entry);
        this._byKey.set(entry.key, entry);
        if (!entriesNamed.has(nameKey)) entriesNamed.set(nameKey, []);
        entriesNamed.get(nameKey).push(entry);
      });
    });
    // a far end named by {name, unit, def_line} is the one entry with that key
    const byIdentity = far => this._byKey.get(far.unit + ":" + far.def_line + ":" + far.name);
    this._entries.forEach(entry => {
      if (!entry.measured) return;
      const row = entry.row;
      (row.bases_resolved || []).forEach(far => {
        const base = byIdentity(far);
        if (base) entry.bases.push(base);
        else entry.unplaced.push({ kind: "base", name: far.name, unit: far.unit, line: far.def_line });
      });
      (row.subclasses || []).forEach(far => {
        const sub = byIdentity(far);
        if (sub) entry.subclasses.push(sub);
        else entry.unplaced.push({ kind: "subclass", name: far.name, unit: far.unit, line: far.def_line });
      });
      (row.holds || []).forEach(held => {
        const nameKey = held.unit + "\u0000" + held.class;
        const answering = rowsNamed.get(nameKey) || 0;
        const listed = entriesNamed.get(nameKey) || [];
        // a held class carries no line, so its far end is the one row of its
        // file with that name; none or several answering refuses the arrow
        if (answering === 1 && listed.length === 1) {
          const relation = { field: held.field, many: !!held.many, holder: entry, target: listed[0] };
          entry.holds.push(relation);
          listed[0].heldBy.push(relation);
        } else {
          const far = { kind: "holds", holder: entry, field: held.field, name: held.class,
            unit: held.unit, answering };
          entry.unplaced.push(far);
          // every listed row the name could have meant is told so on its own diagram
          listed.forEach(target => target.namedBy.push(far));
        }
      });
    });
    // the rank: bases, subclasses and own holds as the scan listed them --
    // an unplaceable holds still counts -- and every placed field holding it
    this._entries.forEach(entry => {
      const row = entry.row;
      if (entry.measured) {
        entry.total = (row.bases_resolved || []).length + (row.subclasses || []).length +
          (row.holds || []).length + entry.heldBy.length;
      }
    });
  }

  /* The options every box's card is measured with: the delta, which
   * ObjectCard draws only for a row its hasDelta accepts, and the bases
   * outside the scanned code up the entry's chain, which a cut chain's
   * sentence names.
   * @param entry: a listed entry (object)
   * @return: {delta: true, outside} for ObjectCard.measure (object)
   */
  _cardOptions(entry) {
    return { delta: true, outside: this._outsideAbove(entry) };
  }

  /* The bases outside the scanned code on an entry and on every class above it.
   * Logic: the entry's own unresolved bases first, then each placed base's,
   *   walking up the chain the scan resolved, every class visited once; a
   *   base that could not be placed is not followed, so a chain cut above it
   *   is said without a name.
   * @param entry: a listed entry (object)
   * @return: [{name, via}], via null for the entry's own bases and otherwise
   *   the name of the class the base is on (array)
   */
  _outsideAbove(entry) {
    const found = [], seen = new Set([entry]);
    // the entry's own bases outside the scanned code, each with no class it is a base of
    (entry.row.bases_unresolved || []).forEach(name => found.push({ name, via: null }));
    /* Collect each placed base's outside bases, then those of the bases above it, each class once.
     * @param bases: the placed base entries to visit (array)
     * @return: nothing; appends {name, via} records to `found`
     */
    const climb = bases => bases.forEach(base => {
      if (seen.has(base)) return;
      seen.add(base);
      // this base's outside bases, each recorded as a base of this base's class
      (base.row.bases_unresolved || []).forEach(name => found.push({ name, via: base.row.name }));
      climb(base.bases);
    });
    climb(entry.bases);
    return found;
  }

  /* The folders the listed classes and records sit in, as a tree built from each one's unit.
   * @return: the root folder, {path, subs: Map(name -> folder), entries, records} (object)
   */
  _folders() {
    const root = { path: "", subs: new Map(), entries: [], records: [] };
    /* The folder a file sits in, every folder on the way down made the first time it is passed.
     * @param unit: the file's uid (string)
     * @return: the file's folder (object)
     */
    const folderOf = unit => {
      let folder = root;
      unit.split("/").slice(0, -1).forEach(part => {
        if (!folder.subs.has(part)) {
          folder.subs.set(part, { path: folder.path ? folder.path + "/" + part : part,
            subs: new Map(), entries: [], records: [] });
        }
        folder = folder.subs.get(part);
      });
      return folder;
    };
    this._entries.forEach(entry => folderOf(entry.unit).entries.push(entry));
    this._records.forEach(record => folderOf(record.unit).records.push(record));
    return root;
  }

  /* One folder of the index, ready to draw: its subfolders merged and
   * sorted, its own classes counted and ranked.
   * Logic: a subfolder with no class of its own and one subfolder merges with it,
   *   down the chain; subfolders sort by name. Own classes split into related (most
   *   first, then name, file, line), none, named but not placed, and not measured.
   * @param folder: a folder from _folders (object)
   * @return: {path, label, count, recordCount, folders, related, quiet, named, unresolved,
   *   records}, count being every class beneath it, never a record, and recordCount every
   *   record beneath it (object)
   */
  _settle(folder) {
    // codepoint order, so the index reads alike in every browser locale
    const byText = (first, second) => first < second ? -1 : first > second ? 1 : 0;
    const byName = (first, second) => byText(first.row.name, second.row.name) ||
      byText(first.unit, second.unit) || first.row.def_line - second.row.def_line;
    const folders = [...folder.subs].map(([name, sub]) => {
      let label = name;
      while (!sub.entries.length && !sub.records.length && sub.subs.size === 1) {
        // the one subfolder's own name and folder, from the map's one entry
        const [[next, only]] = sub.subs;
        label += "/" + next;
        sub = only;
      }
      return Object.assign(this._settle(sub), { label });
    }).sort((first, second) => byText(first.label, second.label));
    const measured = folder.entries.filter(entry => entry.measured);
    return {
      path: folder.path, label: "", folders,
      // its own files' classes and every class in its subfolders
      count: folder.entries.length + folders.reduce((sum, sub) => sum + sub.count, 0),
      // its own files' records and every record in its subfolders, counted apart from the classes
      recordCount: folder.records.length + folders.reduce((sum, sub) => sum + sub.recordCount, 0),
      related: measured.filter(entry => entry.total)
        .sort((first, second) => second.total - first.total || byName(first, second)),
      quiet: measured.filter(entry => this._quiet(entry)).sort(byName),
      named: measured.filter(entry => !entry.total && entry.namedBy.length).sort(byName),
      unresolved: folder.entries.filter(entry => !entry.measured).sort(byName),
      records: [...folder.records].sort(byName) };
  }

  /* Whether the scan measured an entry's relations and found none at all:
   * no inheritance, no holds, and no field naming it that could not be placed.
   * @param entry: one index entry (object)
   * @return: true for a row the index may count as having none (bool)
   */
  _quiet(entry) {
    return entry.measured && !entry.total && !entry.namedBy.length;
  }

  /* ---- clicks and keys ---- */

  /* Run the control a click landed on.
   * @param event: the click event (Event)
   */
  _click(event) {
    const control = closestWithData(event, "lb");
    if (control) this._act(control.getAttribute("data-lb"));
  }

  /* Run a focused control on Enter or Space, the way a click runs it.
   * @param event: the keydown event (KeyboardEvent)
   */
  _keydown(event) {
    if (event.key !== "Enter" && event.key !== " ") return;
    const control = closestWithData(event, "lb");
    if (!control) return;
    // Space would otherwise scroll the pane as well
    event.preventDefault();
    this._act(control.getAttribute("data-lb"));
  }

  /* Run one control by its `data-lb="act|arg"` value.
   * Logic: split on the first separator only, since a folder path may
   *   itself carry one.
   * @param value: the control's data-lb value (string)
   */
  _act(value) {
    const cut = value.indexOf("|");
    const act = cut < 0 ? value : value.slice(0, cut);
    const arg = cut < 0 ? "" : value.slice(cut + 1);
    if (act === "cdhome") this.home();
    else if (act === "cdfold") {
      if (this._unfolded.has(arg)) this._unfolded.delete(arg);
      else this._unfolded.add(arg);
      // the same index, one folder more or less: the reader keeps their place
      this._focus = null;
      this._render(true);
    }
    else if (act === "cdopen") this._open(this._entries[Number(arg)]);
    else if (act === "cdrecord") this._open(this._records[Number(arg)]);
    else if (act === "cdlib") {
      const entry = this._entries[Number(arg)];
      if (entry && typeof this.onOpenLibrary === "function") this.onOpenLibrary(entry.node.id);
    }
    // a record's construction site: its file's Library page, the file named by its uid
    else if (act === "cdsite" && typeof this.onOpenLibrary === "function") this.onOpenLibrary(arg);
  }

  /* Centre the diagram on one entry.
   * @param entry: a listed entry, or undefined for none (object)
   */
  _open(entry) {
    if (!entry) return;
    this._focus = entry;
    this._render(false);
  }

  /* Draw the current page into the pane.
   * Logic: the page's scroller is its own wrapper, rebuilt with the pane, so
   *   a redraw of the same page carries the wrapper's offset across; a new
   *   page starts at its top.
   * @param keepPlace: whether this redraws the page already drawn (bool)
   */
  _render(keepPlace) {
    const before = keepPlace ? this.container.querySelector(".cd-wrap") : null;
    const top = before ? before.scrollTop : 0;
    // the centred record's own page, the centred class's diagram, or the index
    this.container.innerHTML = !this._focus ? this._indexPage() :
      this._focus.record ? this._recordPage(this._focus) : this._classPage(this._focus);
    const after = before ? this.container.querySelector(".cd-wrap") : null;
    if (after) after.scrollTop = top;
  }

  /* ---- the index ---- */

  /* The index page: what it lists, the two counts the scan measured or did
   * not, then the folder tree from the root down.
   * @return: the pane's markup (string)
   */
  _indexPage() {
    const esc = escMarkup;
    // an absence over Python files the scan could not read is stated for the files it read only
    const unread = this._unreadPython();
    // the heading counts what the scan recorded; with nothing recorded and files unread, it says where it looked
    const heading = this._entries.length || !unread ? this._kindCounts(this._entries) :
      "No classes in the files the scan read";
    let markup = '<div class="cd-wrap"><div class="cd-crumb">Design</div>' +
      '<div class="cd-h1">' + esc(heading) + "</div>" +
      '<div class="cd-sub">The codebase\'s folders, each opening into the classes of its own ' +
      "files. A class opens into its design, drawn the way the design books draw a class: " +
      "what it is built on above it, what is built on it below, the classes its fields hold " +
      "to its right and the classes whose fields hold it to its left. Within a folder, the " +
      "classes with the most relations the scan resolved come first.</div>";
    const quiet = this._entries.filter(entry => this._quiet(entry)).length;
    if (quiet) {
      markup += '<div class="cd-note">' + quiet + countWord(quiet, " has ", " have ") +
        esc(this._noTieWords()) + "</div>";
    }
    // the classes whose relations were not measured, counted per language
    const unresolved = new Map();
    this._entries.forEach(entry => {
      if (entry.measured) return;
      const words = this._langWords(entry.node.lang);
      unresolved.set(words, (unresolved.get(words) || 0) + 1);
    });
    unresolved.forEach((count, words) => {
      markup += '<div class="cd-note">' + count + " " + esc(words) + countWord(count,
        " class is not counted among them: its inheritance is not resolved yet.",
        " classes are not counted among them: their inheritance is not resolved yet.") + "</div>";
    });
    if (!this._entries.length) {
      markup += '<div class="cd-sub">' + (unread ?
        "The scan recorded no class, interface or type in the files it read: " +
          unread("any classes") + "." :
        "The scan recorded no class, interface or type in this codebase.") + "</div>";
    }
    // records are read off Python's syntax alone, so their absence means two different things;
    // "none" is said only by a run that states the rule it admits records by, since a run
    // without it never measured which shapes are records
    if (!this.data.nodes.some(node => node.lang === "py")) {
      markup += '<div class="cd-note">Records are inferred for Python only, and this codebase has ' +
        "no Python file.</div>";
    } else if (!this._records.length && this.data.record_admission) {
      markup += '<div class="cd-note">' + (unread ?
        "No inferred records in the Python files the scan read: " + unread("records") + "." :
        "No inferred records: no dictionary shape here is built and read widely enough for the " +
          "scan to admit it as one.") + "</div>";
    }
    return markup + this._level(this._tree) + "</div>";
  }

  /* The words saying how many Python files the scan could not read, or null
   * when it read every one (or the run does not say), so an index sentence
   * stating an absence can say what it could not have seen.
   * @return: a function of the noun for what is unknown, e.g. "records",
   *   giving "2 Python files could not be read, so records in them are not
   *   known"; or null (function or null)
   */
  _unreadPython() {
    const count = this.data.unread_python_files;
    if (typeof count !== "number" || count < 1) return null;
    // the count with its noun, and the pronoun that refers back to those files
    const files = countNoun(count, "Python file", "Python files");
    const them = countWord(count, "it", "them");
    return unknown => files + " could not be read, so " + unknown + " in " + them + " are not known";
  }

  /* The words after "has" saying a class has no tie the scan recorded with
   * another class, the same on the index and on the class's own page.
   * Logic: where the scan read every Python file the absence is measured and
   *   says so; where it could not read some, a tie through them is not known,
   *   so the words state the absence for the files the scan read and say how
   *   many it could not, never that the absence was measured.
   * @return: the words, plain text, e.g. "no recorded inheritance or holds
   *   with another scanned class — measured by the scan, not assumed." (string)
   */
  _noTieWords() {
    const unread = this._unreadPython();
    return "no recorded inheritance or holds with another " + (unread ?
      "class in the files the scan read: " + unread("any ties to classes") + "." :
      "scanned class — measured by the scan, not assumed.");
  }

  /* One level of the tree: its subfolders, each opened where the reader
   * opened it, then its own files' classes -- the related, ranked; then the
   * measured none, the named but not placed, the unresolved, and the inferred
   * records, each under its own head, said once.
   * @param folder: a settled folder, from _settle (object)
   * @return: the level's markup (string)
   */
  _level(folder) {
    let markup = folder.folders.map(sub => this._foldHead(sub) +
      (this._unfolded.has(sub.path) ? '<div class="cd-in">' + this._level(sub) + "</div>" : "")
    ).join("");
    if (folder.related.length) markup += this._table(folder.related, folder.path, true);
    if (folder.quiet.length) {
      markup += '<div class="cd-sec">No recorded relations · ' + folder.quiet.length + "</div>" +
        this._table(folder.quiet, folder.path, false);
    }
    if (folder.named.length) {
      markup += '<div class="cd-sec">Named by a field, not placed · ' + folder.named.length +
        "</div>" + this._table(folder.named, folder.path, false);
    }
    if (folder.unresolved.length) {
      markup += '<div class="cd-sec">Not resolved yet · ' + folder.unresolved.length + "</div>" +
        this._table(folder.unresolved, folder.path, false);
    }
    if (folder.records.length) {
      markup += '<div class="cd-sec">Inferred records · ' + folder.records.length + "</div>" +
        this._recordTable(folder.records, folder.path);
    }
    return markup;
  }

  /* A table of one level's inferred records, each row opening the record's own page.
   * Logic: the table carries its own class beside the shared one, so the
   *   stylesheet gives its fourth cell, the counts phrase, room to read on one
   *   line, while its kind, name and file line up under the ranked table's.
   * @param records: the records, already in order (array)
   * @param dir: the level's folder path, "" at the root (string)
   * @return: the table's markup (string)
   */
  _recordTable(records, dir) {
    const esc = escMarkup;
    return '<table class="cd-t cd-records"><tbody>' + records.map(record => {
      const row = record.row;
      // the file's own name, the folder being the level the row sits in
      const file = record.unit.slice(record.unit.lastIndexOf("/") + 1);
      return '<tr class="cd-row" data-lb="cdrecord|' + record.index + '" data-cd-dir="' + esc(dir) +
        '" role="button" tabindex="0"><td class="cd-kind">record</td><td class="cd-name">' +
        esc(row.name) + '</td><td class="cd-path">' + esc(file) + " · line " + esc(row.def_line) +
        '</td><td class="cd-path">' + esc(ObjectCard.recordCounts(row)) + "</td></tr>";
    }).join("") + "</tbody></table>";
  }

  /* One inferred record's page: its heading, the dashed card centred, the places
   * that build it, the rule that admitted it, and why no arrow is drawn.
   * Logic: the card is ObjectCard's own record card, full, so every field is
   *   listed; the rule is said in plain words from the run's own numbers
   *   (_admissionWords), or a sentence saying the run gives none; no relation
   *   of a record is measured, so nothing else is drawn.
   * @param record: the centred record (object)
   * @return: the pane's markup (string)
   */
  _recordPage(record) {
    const esc = escMarkup, row = record.row;
    const card = ObjectCard.measure(row, this.cardWidth, false);
    const width = card.w + 20, height = card.h + 20;
    const built = row.constructed_at || [];
    // a file's own name, the part of its uid after the last folder
    const fileName = unit => unit.slice(unit.lastIndexOf("/") + 1);
    // per file name, the distinct files the sites carrying that name are in
    const unitsNamed = new Map();
    built.forEach(site => unitsNamed.set(fileName(site.unit),
      (unitsNamed.get(fileName(site.unit)) || new Set()).add(site.unit)));
    // each place that builds the shape, a link opening its file, named by its whole path
    // where another site's file shares its name, so the two never read alike
    const sites = built.map(site => '<span class="cd-link cd-site" data-lb="cdsite|' +
      esc(site.unit) + '" role="link" tabindex="0">' +
      esc(unitsNamed.get(fileName(site.unit)).size > 1 ? site.unit : fileName(site.unit)) +
      " · line " + esc(site.line) + "</span>").join(", ");
    // where the row records no building place, the page says so rather than an empty "built at"
    const builtAt = built.length ? " · built at " + sites : " · the places that build it are not recorded";
    // the run's rule in plain words, one note per sentence
    const rule = this._admissionWords(this.data.record_admission)
      .map(sentence => '<div class="cd-note">' + esc(sentence) + "</div>").join("");
    return '<div class="cd-wrap"><div class="cd-crumb"><span class="cd-link" data-lb="cdhome|" ' +
      'role="button" tabindex="0">Design</span> › ' + esc(row.name) + "</div>" +
      '<div class="cd-h1"><span class="cd-kind">record</span><span class="cd-mono">' + esc(row.name) +
      "</span></div>" +
      '<div class="cd-sub"><span class="cd-mono">' + esc(record.unit) + "</span> · line " +
      esc(row.def_line) + builtAt + "</div>" +
      '<div class="cd-canvas-wrap"><svg class="cd-canvas" width="' + width + '" height="' + height +
      '" viewBox="0 0 ' + width + " " + height + '">' +
      ObjectCard.draw(card, { x: 10, y: 10, cls: "cd-box cd-focus", attrs: { "data-cd-key": record.key } }) +
      "</svg></div>" +
      rule +
      '<div class="cd-note">No arrows: the scan does not measure which classes or functions pass ' +
      "this record.</div>" +
      '<div class="cd-legend"><span>dashed: a shape the code builds and reads without declaring a ' +
      "class — inferred, never declared</span></div></div>";
  }

  /* The sentences a record's page states the run's admission rule in.
   * Logic: the rule is said in plain words filled from the numbers the run
   *   carries beside its rule (record_admission.thresholds), with the upper
   *   bound on its reader count; the rule's own text names its counts by the
   *   data's field names and operators, which a stranger cannot read, so it is
   *   never printed. A run carrying the rule without all five numbers is said
   *   to give none, and a run with no rule is said to state none.
   * @param admission: the run's record_admission, or undefined (object)
   * @return: the sentences, plain text, unescaped (array of string)
   */
  _admissionWords(admission) {
    if (!admission || typeof admission.rule !== "string") {
      return ["The rule that admitted this shape is not stated in this run."];
    }
    const numbers = admission.thresholds || {};
    // each number the sentences need, all present as whole numbers or none used
    const names = ["min_keys", "min_reads", "keys_for_a_read", "min_builds", "read_widely"];
    if (!names.every(name => Number.isInteger(numbers[name]))) {
      return ["This run does not give the numbers of the rule that admitted this shape."];
    }
    // "at least N" with its noun, plural unless N is one
    const atLeast = (number, one, many) => "at least " + countNoun(number, one, many);
    return [
      "Admitted by the run's own rule: a dictionary literal whose every key is a plain string, with " +
        atLeast(numbers.min_keys, "key", "keys") + ", read by " +
        atLeast(numbers.min_reads, "distinct function", "distinct functions") + " that each read at least " +
        numbers.keys_for_a_read + " of its keys, and either built in " +
        atLeast(numbers.min_builds, "place", "places") + " or read by " +
        atLeast(numbers.read_widely, "such function", "such functions") + ".",
      "The count of functions reading it is an upper bound: without type inference, two shapes that " +
        "share " + countNoun(numbers.keys_for_a_read, "key", "keys") +
        " can each collect the other's readers."];
  }

  /* One folder's head: the Library's fold idiom, a control that opens and
   * folds the folder, naming it and how many classes sit beneath it.
   * Logic: a folder with no record beneath it shows its class count alone; one
   *   with records beneath it says both counts in words, so a folder listing
   *   only records never shows a lone 0 that reads as empty.
   * @param folder: a settled folder, from _settle (object)
   * @return: the head's markup (string)
   */
  _foldHead(folder) {
    const esc = escMarkup, open = this._unfolded.has(folder.path);
    const count = folder.recordCount ? countNoun(folder.count, "class", "classes") + " · " +
      countNoun(folder.recordCount, "record", "records") : String(folder.count);
    return '<div class="cd-fold" data-lb="cdfold|' + esc(folder.path) + '" data-cd-dir="' +
      esc(folder.path) + '" data-cd-count="' + folder.count + '" role="button" tabindex="0" ' +
      'aria-expanded="' + open + '"><span class="cd-fold-mark">' + (open ? "▾" : "▸") +
      '</span><span class="cd-dir">' + esc(folder.label) + '</span><span class="cd-count">' +
      count + "</span></div>";
  }

  /* A table of one level's classes, each row opening its diagram.
   * @param entries: the rows, already in order (array)
   * @param dir: the level's folder path, "" at the root (string)
   * @param counted: whether the rows carry their four relation counts (bool)
   * @return: the table's markup (string)
   */
  _table(entries, dir, counted) {
    const esc = escMarkup;
    const head = counted ? '<thead><tr><th scope="col">Kind</th><th scope="col">Name</th>' +
      '<th scope="col">File</th><th class="cd-num" scope="col">Built on</th>' +
      '<th class="cd-num" scope="col">Built on it</th><th class="cd-num" scope="col">Holds</th>' +
      '<th class="cd-num" scope="col">Held by</th></tr></thead>' : "";
    // a measured zero is a fact, drawn dim so the counts that are there read first
    const cell = count => '<td class="cd-num' + (count ? "" : " cd-zero") + '">' + count + "</td>";
    return '<table class="cd-t">' + head + "<tbody>" + entries.map(entry => {
      const row = entry.row;
      // the file's own name, the folder being the level the row sits in
      const file = entry.unit.slice(entry.unit.lastIndexOf("/") + 1);
      return '<tr class="cd-row" data-lb="cdopen|' + entry.index + '" data-cd-dir="' + esc(dir) +
        '"' + (counted ? ' data-cd-total="' + entry.total + '"' : "") +
        ' role="button" tabindex="0"><td class="cd-kind">' + esc(row.kind || "") +
        '</td><td class="cd-name">' + esc(row.name) + '</td><td class="cd-path">' + esc(file) +
        " · line " + esc(row.def_line) + "</td>" +
        (counted ? cell((row.bases_resolved || []).length) + cell((row.subclasses || []).length) +
          cell((row.holds || []).length) + cell(entry.heldBy.length) : "") + "</tr>";
    }).join("") + "</tbody></table>";
  }

  /* How many rows of each kind a list holds, as one phrase, e.g.
   * "12 classes, 3 interfaces and 5 types".
   * @param entries: the rows to count (array)
   * @return: the phrase, plain text (string)
   */
  _kindCounts(entries) {
    const counts = new Map();
    entries.forEach(entry => counts.set(entry.row.kind, (counts.get(entry.row.kind) || 0) + 1));
    // each kind's count with its noun; a kind outside the table reads its own
    // word at one and the plural pluralOf (escape.js) gives it at every other count
    const parts = [...counts].map(([kind, number]) => countNoun(number,
      ...(Object.prototype.hasOwnProperty.call(CLASS_KIND_NOUNS, kind) ? CLASS_KIND_NOUNS[kind]
        : [kind, pluralOf(kind)])));
    if (!parts.length) return "No classes";
    // "a, b and c": every part but the last joined by commas
    return parts.length === 1 ? parts[0]
      : parts.slice(0, -1).join(", ") + " and " + parts[parts.length - 1];
  }

  /* The words a sentence names a language's files by.
   * @param lang: a node's `lang` (string)
   * @return: the words, plain text (string)
   */
  _langWords(lang) {
    return lang === "js" ? "TypeScript and JavaScript" : lang;
  }

  /* ---- one class's page ---- */

  /* One class's page: its heading, the sentence its relations earn, the
   * drawing, what could not be placed, and the key to what the drawing draws.
   * Logic: the key's arrow lines are drawn only under a drawing that has an
   *   arrow, and its line about a subclass's rows only where a drawn box
   *   carries them -- tested by ObjectCard's own hasDelta, so a box whose base
   *   could not be placed, and so draws no arrow, still has its rows
   *   explained; the line saying what a box and its file name open joins
   *   either.
   * @param focus: the centred entry (object)
   * @return: the pane's markup (string)
   */
  _classPage(focus) {
    const esc = escMarkup, row = focus.row;
    const neighbourhood = this._neighbourhood(focus);
    const layout = this._layout(neighbourhood);
    let markup = '<div class="cd-wrap"><div class="cd-crumb"><span class="cd-link" data-lb="cdhome|" ' +
      'role="button" tabindex="0">Design</span> › ' + esc(row.name) + "</div>" +
      '<div class="cd-h1"><span class="cd-kind">' + esc(row.kind || "") + '</span><span class="cd-mono">' +
      esc(row.name) + "</span></div>" +
      '<div class="cd-sub"><span class="cd-mono">' + esc(focus.unit) + "</span> · line " +
      esc(row.def_line) + ' · <span class="cd-link" data-lb="cdlib|' + focus.index +
      '" role="button" tabindex="0">its file in the Library →</span></div>' +
      this._relationSentence(focus) +
      '<div class="cd-canvas-wrap">' + this._draw(neighbourhood, layout) + "</div>" +
      this._unplacedNotes(focus, neighbourhood);
    // the key to the arrows, only under a drawing that has one
    const arrows = layout.edges.length ? "<span>▷ hollow triangle: built on, pointing at the base</span>" +
      "<span>→ arrow: a field holds that class, labelled with the field and 1 (one) or * (many)</span>" : "";
    // the key to a subclass's rows, only where a drawn box carries them; an override's base is
    // the first scanned one declaring the member, which a base outside the scan may precede
    const delta = layout.boxes.some(box => ObjectCard.hasDelta(box.entry.row)) ?
      "<span>under a subclass's members — inherits: kept from its bases unchanged; overrides: " +
      "redefined, each with the first scanned base that declares it; adds: on no base; " +
      "declines: redefined only to raise NotImplementedError or to return an empty value where " +
      "its base computed one, and a declined member is listed once, under declines</span>" : "";
    if (arrows || delta) {
      markup += '<div class="cd-legend">' + arrows + delta +
        "<span>a box opens its own design; the file name above it opens its Library page</span></div>";
    }
    return markup + "</div>";
  }

  /* The sentence above a drawing: the counts the scan measured, the
   * statement that it measured none, or the statement of what it did not
   * resolve for this language. A class only named by fields that could not
   * be placed gets none: the notes under its drawing say what is known.
   * @param focus: the centred entry (object)
   * @return: the sentence's markup, or "" (string)
   */
  _relationSentence(focus) {
    const esc = escMarkup, row = focus.row;
    if (!focus.measured) {
      // inheritance and the class's own fields only: a measured holder's
      // arrow onto it may still be drawn beside it
      return '<div class="cd-note">' + esc("Inheritance is not resolved for " +
        this._langWords(focus.node.lang) + " yet, and neither is what this " +
        (row.kind || "object") + "'s own fields hold; what it is built on is shown on " +
        "its card as written.") + "</div>";
    }
    if (!focus.total && focus.namedBy.length) return "";
    if (!focus.total) {
      return '<div class="cd-note">' + esc("This " + (row.kind || "object") + " has " +
        this._noTieWords()) + "</div>";
    }
    return '<div class="cd-note">' + esc([
      countNoun((row.bases_resolved || []).length, "base", "bases"),
      countNoun((row.subclasses || []).length, "subclass", "subclasses"),
      "holds " + countNoun((row.holds || []).length, "class", "classes"),
      "held by " + countNoun(focus.heldBy.length, "class", "classes")].join(" · ")) +
      " — each as the scan resolved it.</div>";
  }

  /* The notes for every relation of the centred class that has no box to
   * land on -- its own, and every field elsewhere naming it that could not
   * be placed -- and for every base arrow the layout could not point upward.
   * @param focus: the centred entry (object)
   * @param neighbourhood: its neighbourhood, from _neighbourhood (object)
   * @return: the notes' markup, or "" (string)
   */
  _unplacedNotes(focus, neighbourhood) {
    const esc = escMarkup;
    let markup = "";
    // a class whose own field names itself unplaceably holds that note on both lists: said once
    new Set(focus.unplaced.concat(focus.namedBy)).forEach(far => {
      if (far.kind === "holds") markup += this._holdsNote(far);
      else {
        markup += '<div class="cd-note">' + esc(focus.row.name + "'s " + far.kind + " " + far.name +
          " (" + far.unit + ", line " + far.line + ") could not be placed: it is not among this " +
          "page's object rows, so no arrow is drawn.") + "</div>";
      }
    });
    neighbourhood.loops.forEach(loop => {
      markup += '<div class="cd-note">' + esc(loop.from.row.name + " is recorded as built on " +
        loop.to.row.name + ", which is drawn at or below it: the code declares a loop of bases, " +
        "so that arrow is not drawn.") + "</div>";
    });
    return markup;
  }

  /* The one note for a field whose class could not be placed, the same on
   * the holder's diagram and on each diagram the name could have meant.
   * @param far: one unplaced holds, from _buildIndex (object)
   * @return: the note's markup (string)
   */
  _holdsNote(far) {
    // how many rows answer to the name is why no arrow was drawn; a count of
    // one is a lone record, which answers to the name and is not a class
    const why = far.answering
      ? countNoun(far.answering, "object row", "object rows") + " in " + far.unit +
        countWord(far.answering, " answers", " answer") + " to that name"
      : "no object row in " + far.unit + " answers to that name";
    return '<div class="cd-note">' + escMarkup(far.holder.row.name + "'s field " + far.field +
      " holds " + far.name + ", which could not be placed: " + why + ", so no arrow is drawn.") +
      "</div>";
  }

  /* ---- which neighbours are drawn ---- */

  /* The centred class's neighbourhood: which boxes are drawn in each place,
   * which arrows join them, and how many neighbours are only counted.
   * Logic: bases up the chain, then direct subclasses, each row capped; then held
   *   classes and holders on the sides, where a cut direct relative may stand; last,
   *   what is drawn nowhere is counted and every arrow between drawn boxes is drawn.
   * @param focus: the centred entry (object)
   * @return: {focus, levels, hiddenAtLevel, hiddenAbove, subs, hiddenSubs,
   *   left, hiddenLeft, right, hiddenRight, isa, holds, loops} (object)
   */
  _neighbourhood(focus) {
    // the most boxes one row of bases or subclasses draws, the most a side
    // column stacks, and the most levels of bases drawn above the class
    const MAX_ROW = 4, MAX_SIDE = 5, MAX_LEVELS = 4;
    const neighbourhood = { focus, levels: [], hiddenAtLevel: [], hiddenAbove: 0, subs: [], hiddenSubs: 0,
      left: [], hiddenLeft: 0, right: [], hiddenRight: 0, isa: [], holds: [], loops: [] };

    // 1) every ancestor the resolved chain reaches
    const level = new Map([[focus, 0]]);
    const ancestors = [];
    for (let queue = [focus]; queue.length;) {
      queue.shift().bases.forEach(base => {
        if (level.has(base)) return;
        level.set(base, 1);
        ancestors.push(base);
        queue.push(base);
      });
    }
    // each base sits one level above its highest child, so every inheritance
    // arrow points up; passes are bounded, so a loop the code declares ends
    for (let pass = 0; pass < ancestors.length; pass++) {
      let moved = false;
      [focus].concat(ancestors).forEach(child => child.bases.forEach(base => {
        if (base === focus || level.get(base) >= level.get(child) + 1) return;
        level.set(base, level.get(child) + 1);
        moved = true;
      }));
      if (!moved) break;
    }

    // 2) the levels drawn: a base is drawn only beside a drawn child, at most
    // MAX_ROW per level, in the order its children name it
    const drawn = new Set([focus]);
    const drawnInOrder = [focus];
    for (let k = 1; k <= MAX_LEVELS; k++) {
      const candidates = [];
      drawnInOrder.forEach(child => child.bases.forEach(base => {
        if (level.get(base) === k && !candidates.includes(base)) candidates.push(base);
      }));
      if (!candidates.length) break;
      const row = candidates.slice(0, MAX_ROW);
      row.forEach(base => { drawn.add(base); drawnInOrder.push(base); });
      neighbourhood.levels.push(row);
    }

    // 3) the direct subclasses, one row; one that is also an ancestor (a loop
    // the code declares) keeps to its level
    const below = sub => !level.has(sub);
    neighbourhood.subs = focus.subclasses.filter(sub => below(sub) && !drawn.has(sub)).slice(0, MAX_ROW);
    neighbourhood.subs.forEach(sub => drawn.add(sub));

    // 4) the side columns. Each arrow on the class's left or right edge needs
    // its own pin and room for its label beside it, so a side takes no more
    // arrows than the class's height holds at one per 14 units
    const focusHeight = ObjectCard.measure(focus.row, this.cardWidth, true, this._cardOptions(focus)).h;
    const capacity = Math.max(1, Math.floor((focusHeight - 8) / 14));
    // a relative the rows cut stands on a side only where its inheritance
    // arrow meets the class itself: a direct subclass, or a direct base no
    // drawn base also names; any other ancestor keeps to its level
    const sideable = target => !level.has(target) || (focus.bases.includes(target) &&
      !drawnInOrder.some(child => child !== focus && child.bases.includes(target)));
    // a side box's arrows on the class's edge: every holds between the two,
    // and its inheritance arrow where it is a direct base or subclass
    const arrowsWith = target => focus.holds.filter(relation => relation.target === target).length +
      focus.heldBy.filter(relation => relation.holder === target).length +
      (focus.bases.includes(target) || focus.subclasses.includes(target) ? 1 : 0);
    // fills one column in order -- the first always, then each while the
    // column and the class's edge have room -- and returns how many it counts
    const fill = (candidates, column, pins) => {
      let hidden = 0, full = false;
      candidates.forEach(target => {
        const needed = arrowsWith(target);
        if (sideable(target) && !full && column.length < MAX_SIDE &&
            (!column.length || pins + needed <= capacity)) {
          column.push(target);
          drawn.add(target);
          pins += needed;
        } else {
          full = full || sideable(target);
          hidden++;
        }
      });
      return hidden;
    };
    // each class once, in the order the relations name it, not drawn already
    const undrawn = targets => targets.filter((target, i) =>
      !drawn.has(target) && targets.indexOf(target) === i);
    const selfHolds = focus.holds.filter(relation => relation.target === focus).length;
    neighbourhood.hiddenRight = fill(undrawn(focus.holds.map(relation => relation.target)),
      neighbourhood.right, 2 * selfHolds);
    neighbourhood.hiddenLeft = fill(undrawn(focus.heldBy.map(relation => relation.holder)),
      neighbourhood.left, 0);

    // 5) counted, never dropped: each ancestor and subclass drawn nowhere --
    // an ancestor at the level it sits on, past the drawn levels further up
    ancestors.forEach(base => {
      if (drawn.has(base)) return;
      const depth = level.get(base), counts = neighbourhood.hiddenAtLevel;
      if (depth <= neighbourhood.levels.length) counts[depth - 1] = (counts[depth - 1] || 0) + 1;
      else neighbourhood.hiddenAbove++;
    });
    neighbourhood.hiddenSubs = focus.subclasses.filter(sub => below(sub) && !drawn.has(sub)).length;

    // 6) every inheritance arrow between two drawn boxes, wherever each stands
    drawnInOrder.forEach(child => child.bases.forEach(base => {
      if (!drawn.has(base)) return;
      // an arrow that would point down closes a loop of bases: said, not drawn
      if (base === focus || level.get(base) <= level.get(child)) {
        neighbourhood.loops.push({ from: child, to: base });
      } else neighbourhood.isa.push({ from: child, to: base });
    }));
    focus.subclasses.forEach(sub => {
      // a subclass that is also an ancestor is drawn, and its loop said, at its level
      if (below(sub) && drawn.has(sub)) neighbourhood.isa.push({ from: sub, to: focus });
    });

    // 7) every holds arrow between two drawn boxes, the centred class at one end
    focus.holds.forEach(relation => {
      if (drawn.has(relation.target)) {
        neighbourhood.holds.push({ from: focus, to: relation.target, relation });
      }
    });
    focus.heldBy.forEach(relation => {
      // a field of the class holding the class itself was taken above, once
      if (relation.holder !== focus && drawn.has(relation.holder)) {
        neighbourhood.holds.push({ from: relation.holder, to: focus, relation });
      }
    });
    return neighbourhood;
  }

  /* ---- layout: one pass, from the cards' own sizes and text-width estimates ---- */

  /* Lay the neighbourhood out: a box for each drawn class, a route for each
   * arrow, a place for each count.
   * Logic: stacks bases, the middle band (holders, class, held) and subclasses;
   *   sizes the side gutters; places boxes; gives each channel one lane per run;
   *   pins each arrow's ends on its boxes' edges and routes it orthogonally.
   * @param neighbourhood: the neighbourhood, from _neighbourhood (object)
   * @return: {boxes, focusBox, edges, mores, width, height} (object)
   */
  _layout(neighbourhood) {
    // GAP: between boxes in a row; STACK_GAP: between boxes in a side column;
    // LINK_HEIGHT: the file link's row above each card; PAD: the drawing's
    // margin; MORE_HEIGHT: a count line's height
    const GAP = 28, STACK_GAP = 24, LINK_HEIGHT = 18, PAD = 24, MORE_HEIGHT = 18;
    // LANE: between two runs in a channel, room for a label above each;
    // CHANNEL_TOP: a channel's first lane below the row above it, room for a
    // triangle; CHANNEL_BOTTOM: its last lane above the row below;
    // CHANNEL_MIN: an empty channel; SIDE_LANE: between two runs in a side
    // gutter; OUTER: the margin of the gutter that carries a run past whole rows
    const LANE = 16, CHANNEL_TOP = 24, CHANNEL_BOTTOM = 14, CHANNEL_MIN = 40;
    const SIDE_LANE = 8, OUTER = 18;
    // PIN_GAP: the widest spacing of the pins on a box's top or bottom edge
    const PIN_GAP = 36;
    /* Build one box for a listed entry, its card measured and its position unset.
     * @param entry: a listed entry (object)
     * @param side: "left" or "right" for a side-column box, "" otherwise (string)
     * @return: the box, {entry, side, card, w, h, x, y, row} (object)
     */
    const makeBox = (entry, side) => {
      // the capped card with its delta, sized here once and drawn by ObjectCard where this layout puts it
      const card = ObjectCard.measure(entry.row, this.cardWidth, true, this._cardOptions(entry));
      return { entry, side, card, w: card.w, h: card.h, x: 0, y: 0, row: -1 };
    };

    // 1) rows, top to bottom
    const rows = [];
    for (let k = neighbourhood.levels.length; k >= 1; k--) {
      rows.push({ kind: "base", boxes: neighbourhood.levels[k - 1].map(entry => makeBox(entry, "")),
        more: neighbourhood.hiddenAtLevel[k - 1] || 0, noun: k === 1 ? "base" : "base at this level" });
    }
    const middle = rows.length;
    const focusBox = makeBox(neighbourhood.focus, "");
    rows.push({ kind: "middle", boxes: [focusBox],
      left: neighbourhood.left.map(entry => makeBox(entry, "left")),
      right: neighbourhood.right.map(entry => makeBox(entry, "right")) });
    if (neighbourhood.subs.length) {
      rows.push({ kind: "subs", boxes: neighbourhood.subs.map(entry => makeBox(entry, "")),
        more: neighbourhood.hiddenSubs, noun: "subclass" });
    }
    const boxOf = new Map();
    rows.forEach((row, i) => row.boxes.concat(row.left || [], row.right || []).forEach(box => {
      box.row = i;
      boxOf.set(box.entry, box);
    }));

    // 2) arrows, each with the kind of route its two ends call for
    const edges = neighbourhood.isa
      .map(arrow => ({ kind: "isa", from: boxOf.get(arrow.from), to: boxOf.get(arrow.to) }))
      .concat(neighbourhood.holds.map(arrow => ({ kind: "holds", from: boxOf.get(arrow.from),
        to: boxOf.get(arrow.to), label: this._holdsLabel(arrow.relation) })));
    // the name one end of one arrow goes by, for its pin and its lane
    const end = (edge, which) => "e" + edge.id + ":" + which;
    edges.forEach((edge, i) => {
      edge.id = i;
      const other = edge.from === focusBox ? edge.to : edge.from;
      if (edge.from === edge.to) edge.route = "self";
      else if (other.side) { edge.route = "side"; edge.side = other.side; }
      else if (Math.abs(edge.from.row - edge.to.row) === 1) edge.route = "channel";
      else edge.route = "long";
      edge.labelWidth = edge.label ? textW(edge.label, 10.5, true) : 0;
    });

    // 3) the side gutters: one lane per arrow, and room beside each end for
    // the labels that end there
    const gutter = { left: null, right: null };
    ["left", "right"].forEach(side => {
      const runs = edges.filter(edge => (edge.route === "side" && edge.side === side) ||
        (edge.route === "self" && side === "right"));
      if (!runs.length) { gutter[side] = { runs, width: 0, near: 0 }; return; }
      // the widest label among the runs ending at the class, or at the side box
      const widest = atClass => Math.max(0, ...runs.filter(edge => (edge.to === focusBox) === atClass)
        .map(edge => edge.labelWidth));
      const nearLabel = widest(true), farLabel = widest(false);
      const near = nearLabel ? nearLabel + 26 : 16;
      const far = farLabel ? farLabel + 26 : 16;
      gutter[side] = { runs, near, width: near + (runs.length - 1) * SIDE_LANE + far };
    });

    // 4) horizontal places, relative to the class's own left edge
    // a row of n boxes: n cards and the n - 1 gaps between them
    const rowWidth = boxes => boxes.length * focusBox.w + (boxes.length - 1) * GAP;
    const centre = focusBox.w / 2;
    focusBox.x = 0;
    rows[middle].left.forEach(box => { box.x = -gutter.left.width - box.w; });
    rows[middle].right.forEach(box => { box.x = focusBox.w + gutter.right.width; });
    rows.forEach(row => {
      if (row.kind === "middle") return;
      const start = centre - rowWidth(row.boxes) / 2;
      row.boxes.forEach((box, i) => { box.x = start + i * (box.w + GAP); });
    });
    const mores = [];
    let minX = 0;
    boxOf.forEach(box => { minX = Math.min(minX, box.x); });
    rows.forEach(row => {
      if (!row.more) return;
      const last = row.boxes[row.boxes.length - 1];
      // "+N more" and the row's noun, made plural past one
      const text = "+" + row.more + " more " + countWord(row.more, row.noun,
        row.noun === "subclass" ? "subclasses" : row.noun.replace(/^base/, "bases"));
      if (row.kind === "subs") {
        // under the subclasses, centred
        mores.push({ row, text, below: true, x: centre, anchor: "middle" });
        minX = Math.min(minX, centre - textW(text, 11, false) / 2);
      } else {
        // beside a row of bases, whose channels above and below carry lines
        mores.push({ row, text, x: last.x + last.w + 14, anchor: "start" });
      }
    });
    // a run past whole rows travels in its own gutter, left of every box and count
    const longRuns = edges.filter(edge => edge.route === "long");
    longRuns.forEach((edge, k) => { edge.outerX = minX - OUTER - k * SIDE_LANE; });
    const aboveText = neighbourhood.hiddenAbove
      ? "+" + countNoun(neighbourhood.hiddenAbove, "more class", "more classes") +
        " further up the chain" : "";

    // 5) channels: one lane per isa bus (one per base), per holds run, and
    // per end of a long run, in the channel beside that end
    const channels = rows.slice(0, -1).map(() => ({ lanes: [] }));
    const laneFor = (channel, key) => {
      const lanes = channels[channel].lanes;
      if (!lanes.includes(key)) lanes.push(key);
      return key;
    };
    edges.forEach(edge => {
      if (edge.route === "channel") {
        const upper = Math.min(edge.from.row, edge.to.row);
        edge.channel = upper;
        // the children of one base share its bus and its triangle
        edge.lane = laneFor(upper, edge.kind === "isa" ? "bus " + edge.to.entry.key : end(edge, "run"));
      } else if (edge.route === "long") {
        const up = edge.to.row < edge.from.row;
        // the channel beside each end: above a row the run leaves upward, below one it leaves downward
        edge.fromChannel = up ? edge.from.row - 1 : edge.from.row;
        edge.toChannel = up ? edge.to.row : edge.to.row - 1;
        edge.fromLane = laneFor(edge.fromChannel, end(edge, "from"));
        edge.toLane = laneFor(edge.toChannel, end(edge, "to"));
      }
    });

    // 6) vertical places, top to bottom
    let y = PAD + (aboveText ? MORE_HEIGHT + 6 : 0);
    // a side column's height: each box with its link row, and the gaps between
    const stackHeight = boxes => boxes.reduce((sum, box) => sum + LINK_HEIGHT + box.h, 0) +
      Math.max(0, boxes.length - 1) * STACK_GAP;
    rows.forEach((row, i) => {
      row.top = y;
      if (row.kind === "middle") {
        const leftHeight = stackHeight(row.left) + (neighbourhood.hiddenLeft ? MORE_HEIGHT : 0);
        const rightHeight = stackHeight(row.right) + (neighbourhood.hiddenRight ? MORE_HEIGHT : 0);
        row.height = Math.max(LINK_HEIGHT + focusBox.h, leftHeight, rightHeight);
        // the class centred in its band, under its own link row
        focusBox.y = y + (row.height - LINK_HEIGHT - focusBox.h) / 2 + LINK_HEIGHT;
        // each side column centred in the band, its own count under it
        [["left", row.left, leftHeight, neighbourhood.hiddenLeft],
          ["right", row.right, rightHeight, neighbourhood.hiddenRight]]
          .forEach(([side, boxes, columnHeight, hidden]) => {
            let at = y + (row.height - columnHeight) / 2;
            boxes.forEach(box => { box.y = at + LINK_HEIGHT; at += LINK_HEIGHT + box.h + STACK_GAP; });
            if (hidden) {
              const text = "+" + countNoun(hidden, "more class", "more classes") +
                (side === "left" ? countWord(hidden, " holds it", " hold it") : " it holds");
              // under the column's last box; a column of none, beside the class past its gutter
              mores.push(boxes.length
                ? { text, x: boxes[0].x + boxes[0].w / 2, y: at - STACK_GAP + MORE_HEIGHT, anchor: "middle" }
                : { text, y: focusBox.y + focusBox.h / 2 + 4,
                  x: side === "left" ? focusBox.x - gutter.left.width - 14
                    : focusBox.x + focusBox.w + gutter.right.width + 14,
                  anchor: side === "left" ? "end" : "start" });
            }
          });
      } else {
        row.height = Math.max(...row.boxes.map(box => LINK_HEIGHT + box.h));
        // bases sit on their row's floor, so every triangle meets its channel
        // at one height; subclasses hang from their row's ceiling
        row.boxes.forEach(box => {
          box.y = row.kind === "base" ? y + row.height - box.h : y + LINK_HEIGHT;
        });
        // a count under the subclasses takes a line of its own below the row
        if (row.kind === "subs" && row.more) row.height += MORE_HEIGHT + 6;
      }
      y += row.height;
      if (i < channels.length) {
        const lanes = channels[i].lanes.length;
        channels[i].top = y;
        channels[i].height = lanes ? CHANNEL_TOP + (lanes - 1) * LANE + CHANNEL_BOTTOM : CHANNEL_MIN;
        y += channels[i].height;
      }
    });
    mores.forEach(more => {
      if (more.below) more.y = more.row.top + more.row.height - 6;
      else if (more.row) {
        const last = more.row.boxes[more.row.boxes.length - 1];
        more.y = last.y + last.h / 2 + 4;
      }
    });
    // the count of bases further up, centred over the class in the top margin
    if (aboveText) mores.push({ text: aboveText, x: focusBox.x + centre, y: PAD + 12, anchor: "middle" });
    // the y of one lane: the channel's first lane, then one LANE per lane before it
    const laneY = (channel, key) => channels[channel].top + CHANNEL_TOP +
      channels[channel].lanes.indexOf(key) * LANE;

    // 7) pins: each arrow end gets its own point on its box's edge, ordered
    // along the edge by where the arrow heads, so runs leaving one box do not
    // cross; the children of one base share one point on its floor
    // how far a box's file link reaches in from its right end, with a margin
    const linkWidth = box => textW(this._linkText(box.entry), 9, true) + 10;
    const requests = new Map();   // box -> side -> [{key, ranks}]
    const ask = (box, side, key, rank) => {
      if (!requests.has(box)) requests.set(box, { top: [], bottom: [], left: [], right: [] });
      const list = requests.get(box)[side];
      const found = list.find(request => request.key === key);
      if (found) found.ranks.push(rank);
      else list.push({ key, ranks: [rank] });
    };
    const centreX = box => box.x + box.w / 2, centreY = box => box.y + box.h / 2;
    edges.forEach(edge => {
      const from = edge.from, to = edge.to;
      if (edge.route === "self") {
        // a class holding itself: a loop from the top of its right edge
        ask(from, "right", end(edge, "from"), -1e6);
        ask(to, "right", end(edge, "to"), -1e6 + 1);
      } else if (edge.route === "side") {
        // the class's edge facing the column, and the column box's edge facing the class
        const sideBox = from === focusBox ? to : from;
        const sideFacing = edge.side === "right" ? "left" : "right";
        ask(focusBox, edge.side, end(edge, from === focusBox ? "from" : "to"), centreY(sideBox));
        ask(sideBox, sideFacing, end(edge, from === focusBox ? "to" : "from"), centreY(focusBox));
      } else if (edge.route === "channel") {
        const lower = from.row > to.row ? from : to, upper = lower === from ? to : from;
        ask(lower, "top", end(edge, lower === from ? "from" : "to"), centreX(upper));
        // an isa bus meets its base at one shared point
        ask(upper, "bottom", edge.kind === "isa" ? "bus" : end(edge, upper === from ? "from" : "to"),
          centreX(lower));
      } else {
        const up = to.row < from.row;
        ask(from, up ? "top" : "bottom", end(edge, "from"), edge.outerX);
        ask(to, up ? "bottom" : "top", end(edge, "to"), edge.outerX);
      }
    });
    const pinAt = new Map();      // box -> side -> key -> coordinate along the edge
    requests.forEach((sides, box) => {
      const placed = {};
      Object.keys(sides).forEach(side => {
        // one request per end, ranked by the mean of where its arrows head
        const list = sides[side].map(request => ({ key: request.key,
          rank: request.ranks.reduce((sum, rank) => sum + rank, 0) / request.ranks.length }));
        list.sort((first, second) => first.rank - second.rank);
        // the span a side's pins spread over: the top edge keeps clear of the
        // file link written above its right end
        const span = side === "top" ? [box.x + 14, box.x + box.w - 14 - linkWidth(box)]
          : side === "bottom" ? [box.x + 14, box.x + box.w - 14]
          : [box.y + 12, box.y + box.h - 12];
        if (span[1] < span[0]) span[1] = span[0];
        let at;
        if (side === "top" || side === "bottom") {
          // a block centred on the box, so a lone pin sits mid-edge and a line
          // to a box straight above or below runs straight; kept inside the span
          const gap = list.length > 1 ? Math.min(PIN_GAP, (span[1] - span[0]) / (list.length - 1)) : 0;
          const pinsLength = gap * (list.length - 1);
          const first = Math.min(Math.max(span[0], box.x + box.w / 2 - pinsLength / 2), span[1] - pinsLength);
          at = i => first + i * gap;
        } else {
          // a side edge spreads its pins end to end over its span, a lone pin
          // mid-edge: each carries a label, so the pitch is kept as wide as the
          // edge allows -- the class's capacity keeps it at about 14 units or more
          at = i => list.length === 1 ? (span[0] + span[1]) / 2
            : span[0] + (span[1] - span[0]) * i / (list.length - 1);
        }
        const map = new Map();
        // each pin on the half unit, so a straight line draws crisp
        list.forEach((request, i) => { map.set(request.key, Math.round(at(i) * 2) / 2); });
        placed[side] = map;
      });
      pinAt.set(box, placed);
    });
    // the coordinate of one end's pin along its box's edge
    const pin = (box, side, key) => pinAt.get(box)[side].get(key);

    // 8) side gutter lanes: an arrow climbing to a higher end takes a lane
    // nearer the class the higher that end is, one descending the nearer the
    // lower, so no run crosses another's rising or falling leg; a loop takes
    // the nearest lane, its pins being the highest on the edge
    ["left", "right"].forEach(side => {
      const focusEdgeX = side === "right" ? focusBox.x + focusBox.w : focusBox.x;
      const direction = side === "right" ? 1 : -1;
      const runs = gutter[side].runs.map(edge => {
        const atClass = edge.from === focusBox ? "from" : "to";
        const focusPinY = pin(focusBox, side, end(edge, atClass));
        const farPinY = edge.route === "self" ? pin(focusBox, "right", end(edge, "to"))
          : pin(atClass === "from" ? edge.to : edge.from, side === "right" ? "left" : "right",
              end(edge, atClass === "from" ? "to" : "from"));
        // climbing runs by their far end's height, then descending runs by its depth
        const order = edge.route === "self" ? -1e9 : farPinY < focusPinY ? farPinY : -farPinY;
        return { edge, focusPinY, farPinY, order };
      });
      runs.sort((first, second) => first.order - second.order);
      runs.forEach((run, k) => {
        run.edge.laneX = focusEdgeX + direction * (gutter[side].near + k * SIDE_LANE);
        run.edge.focusPinY = run.focusPinY;
        run.edge.farPinY = run.farPinY;
      });
    });

    // 9) paths and label places
    edges.forEach(edge => {
      const from = edge.from, to = edge.to;
      let points;
      if (edge.route === "self") {
        const right = focusBox.x + focusBox.w;
        points = [[right, edge.focusPinY], [edge.laneX, edge.focusPinY],
          [edge.laneX, edge.farPinY], [right, edge.farPinY]];
      } else if (edge.route === "side") {
        const sideBox = from === focusBox ? to : from;
        const focusX = edge.side === "right" ? focusBox.x + focusBox.w : focusBox.x;
        const sideX = edge.side === "right" ? sideBox.x : sideBox.x + sideBox.w;
        const fromX = from === focusBox ? focusX : sideX, toX = from === focusBox ? sideX : focusX;
        const fromY = from === focusBox ? edge.focusPinY : edge.farPinY;
        const toY = from === focusBox ? edge.farPinY : edge.focusPinY;
        points = [[fromX, fromY], [edge.laneX, fromY], [edge.laneX, toY], [toX, toY]];
      } else if (edge.route === "channel") {
        const up = to.row < from.row;
        const fromX = pin(from, up ? "top" : "bottom", end(edge, "from"));
        // an isa arrow always climbs, and lands on its base's shared point
        const toX = pin(to, up ? "bottom" : "top", edge.kind === "isa" ? "bus" : end(edge, "to"));
        const lane = laneY(edge.channel, edge.lane);
        points = [[fromX, up ? from.y : from.y + from.h], [fromX, lane], [toX, lane],
          [toX, up ? to.y + to.h : to.y]];
      } else {
        const up = to.row < from.row;
        const fromX = pin(from, up ? "top" : "bottom", end(edge, "from"));
        const toX = pin(to, up ? "bottom" : "top", end(edge, "to"));
        const fromLane = laneY(edge.fromChannel, edge.fromLane);
        const toLane = laneY(edge.toChannel, edge.toLane);
        points = [[fromX, up ? from.y : from.y + from.h], [fromX, fromLane], [edge.outerX, fromLane],
          [edge.outerX, toLane], [toX, toLane], [toX, up ? to.y + to.h : to.y]];
      }
      edge.points = points;
      if (edge.label) edge.labelAt = this._labelPlace(points, edge.labelWidth);
    });

    // 10) the frame: everything drawn -- each box with its link row, the ring,
    // every arrow corner, every label and count by its estimated extent --
    // moved to sit one margin in, and the drawing sized to hold it all
    const extent = { left: Infinity, top: Infinity, right: -Infinity, bottom: -Infinity };
    const take = (left, top, right, bottom) => {
      extent.left = Math.min(extent.left, left); extent.top = Math.min(extent.top, top);
      extent.right = Math.max(extent.right, right); extent.bottom = Math.max(extent.bottom, bottom);
    };
    // a text from its anchor point: its estimated width placed by its anchor,
    // one font size above its baseline and a third of one below
    const takeText = (x, y, width, anchor, size) => {
      const left = anchor === "start" ? x : anchor === "end" ? x - width : x - width / 2;
      take(left, y - size, left + width, y + size / 3);
    };
    boxOf.forEach(box => take(box.x, box.y - LINK_HEIGHT, box.x + box.w, box.y + box.h));
    take(focusBox.x - 4, focusBox.y - 4, focusBox.x + focusBox.w + 4, focusBox.y + focusBox.h + 4);
    edges.forEach(edge => {
      edge.points.forEach(([x, y]) => take(x, y, x, y));
      if (edge.labelAt) takeText(edge.labelAt.x, edge.labelAt.y, edge.labelWidth, edge.labelAt.anchor, 10.5);
    });
    mores.forEach(more => takeText(more.x, more.y, textW(more.text, 11, false), more.anchor, 11));
    const shiftX = PAD - extent.left, shiftY = PAD - extent.top;
    boxOf.forEach(box => { box.x += shiftX; box.y += shiftY; });
    edges.forEach(edge => {
      edge.points.forEach(point => { point[0] += shiftX; point[1] += shiftY; });
      if (edge.labelAt) { edge.labelAt.x += shiftX; edge.labelAt.y += shiftY; }
    });
    mores.forEach(more => { more.x += shiftX; more.y += shiftY; });
    const width = Math.ceil(extent.right - extent.left + 2 * PAD);
    const height = Math.ceil(extent.bottom - extent.top + 2 * PAD);

    return { boxes: [...boxOf.values()], focusBox, edges, mores, width, height };
  }

  /* A holds arrow's label: the field's name, cut only where it must be, then
   * its mark whole -- `1` for one held object, `*` for many.
   * @param relation: one resolved holds relation (object)
   * @return: the label, plain text (string)
   */
  _holdsLabel(relation) {
    const mark = " " + (relation.many ? "*" : "1");
    // the name gets the label's widest room, 200 units, less the mark's own
    return fit(relation.field, 200 - textW(mark, 10.5, true), 10.5, true) + mark;
  }

  /* Where an arrow's label sits: above the last level run before the
   * arrowhead, against the arrowhead's end of it, or beside the final leg
   * when that run is too short to hold it.
   * @param points: the arrow's path corners, source first (array of [x, y])
   * @param labelWidth: the label's estimated width (number)
   * @return: {x, y, anchor} -- the text's anchor point and its text-anchor (object)
   */
  _labelPlace(points, labelWidth) {
    const last = points[points.length - 1];
    const before = points[points.length - 2];
    // the last horizontal run: the final segment itself, or the one before a final vertical leg
    let runStart, runEnd;
    if (before[1] === last[1]) { runStart = before; runEnd = last; }
    else { runStart = points[points.length - 3]; runEnd = before; }
    const length = Math.abs(runEnd[0] - runStart[0]);
    if (length >= labelWidth + 14) {
      const leftward = runEnd[0] < runStart[0];
      // against the arrowhead end, clear of the head itself
      const gap = before[1] === last[1] ? 12 : 6;
      return { x: runEnd[0] + (leftward ? gap : -gap), y: runEnd[1] - 4, anchor: leftward ? "start" : "end" };
    }
    // a short run: beside the final leg, halfway along it
    return { x: last[0] + 6, y: (before[1] + last[1]) / 2 + 4, anchor: "start" };
  }

  /* The text a box's file link shows: the name the run decided for the
   * file, and the class's line.
   * Logic: the run's label (folder added only where two files share a name) and
   *   the line, kept under half the box so a lone line onto its top lands mid-edge;
   *   too long, it drops the line (the tooltip keeps it), and only then is cut.
   * @param entry: one index entry (object)
   * @return: the link text, plain (string)
   */
  _linkText(entry) {
    const label = entry.node.label || entry.unit;
    const withLine = label + ":" + entry.row.def_line + " ↗";
    if (textW(withLine, 9, true) <= this._linkBudget()) return withLine;
    return fit(label + " ↗", this._linkBudget(), 9, true);
  }

  /* The widest a box's file link draws: under half the card, so the middle
   * of the box's top edge stays clear for a line.
   * @return: the width in drawing units (number)
   */
  _linkBudget() {
    return this.cardWidth / 2 - 20;
  }

  /* ---- drawing ---- */

  /* Draw the laid-out diagram as one SVG at its own size, which the
   * stylesheet shrinks to its column and never past it.
   * Logic: the arrow markers, then every arrow under every box, then each
   *   label, the ring around the centred class, each box and its file link,
   *   and the counts of what is not drawn.
   * @param neighbourhood: the neighbourhood (object)
   * @param layout: its layout, from _layout (object)
   * @return: the <svg> markup (string)
   */
  _draw(neighbourhood, layout) {
    const esc = escMarkup, focusBox = layout.focusBox;
    let svg = '<svg class="cd-canvas" width="' + layout.width + '" height="' + layout.height +
      '" viewBox="0 0 ' + layout.width + " " + layout.height + '" role="group" aria-label="' +
      esc("The design of " + neighbourhood.focus.row.name) + '">' + this._defs();
    layout.edges.forEach(edge => {
      // the path's corners as one move then straight lines
      const pathData = edge.points.map((point, i) => (i ? "L" : "M") + point[0] + "," + point[1]).join(" ");
      svg += '<path class="cd-edge cd-' + edge.kind + '" data-cd-from="' + esc(edge.from.entry.key) +
        '" data-cd-to="' + esc(edge.to.entry.key) + '" d="' + pathData + '" marker-end="url(#' +
        (edge.kind === "isa" ? "cd-tri" : "cd-open") + ')"/>';
    });
    layout.edges.forEach(edge => {
      if (!edge.labelAt) return;
      svg += '<text class="cd-label" data-cd-from="' + esc(edge.from.entry.key) + '" data-cd-to="' +
        esc(edge.to.entry.key) + '" x="' + edge.labelAt.x + '" y="' + edge.labelAt.y +
        '" text-anchor="' + edge.labelAt.anchor + '">' + esc(edge.label) + "</text>";
    });
    // the ring, four units outside the centred box on every side
    svg += '<rect class="cd-ring" x="' + (focusBox.x - 4) + '" y="' + (focusBox.y - 4) + '" width="' +
      (focusBox.w + 8) + '" height="' + (focusBox.h + 8) + '" rx="11"/>';
    layout.boxes.forEach(box => { svg += this._drawBox(box, box === focusBox); });
    layout.mores.forEach(more => {
      svg += '<text class="cd-more" x="' + more.x + '" y="' + more.y + '" text-anchor="' + more.anchor +
        '">' + esc(more.text) + "</text>";
    });
    return svg + "</svg>";
  }

  /* The marker definitions every arrow references: the hollow triangle
   * that points at a base, and the open head that points at a held class.
   * @return: one <defs> block (string)
   */
  _defs() {
    return "<defs>" +
      '<marker id="cd-tri" markerUnits="userSpaceOnUse" viewBox="0 0 14 12" markerWidth="16" ' +
      'markerHeight="14" refX="13" refY="6" orient="auto"><path d="M1,1 L13,6 L1,11 Z" ' +
      'class="cd-tri-head"/></marker>' +
      '<marker id="cd-open" markerUnits="userSpaceOnUse" viewBox="0 0 10 10" markerWidth="12" ' +
      'markerHeight="12" refX="9" refY="5" orient="auto"><path d="M1,1 L9,5 L1,9" ' +
      'class="cd-open-head"/></marker></defs>';
  }

  /* One box: ObjectCard's own card where the layout put it, then its file link.
   * Logic: every box carries its identity; every box but the centred one
   *   is also the control that re-centres the diagram on its class.
   * @param box: the laid-out box (object)
   * @param isFocus: whether this box is the centred class (bool)
   * @return: the box's markup (string)
   */
  _drawBox(box, isFocus) {
    const esc = escMarkup, entry = box.entry;
    const attrs = { "data-cd-key": entry.key };
    if (!isFocus) {
      Object.assign(attrs, { "data-lb": "cdopen|" + entry.index, role: "button", tabindex: "0",
        "aria-label": "Open the design of " + entry.row.name });
    }
    return ObjectCard.draw(box.card, { x: box.x, y: box.y,
      cls: isFocus ? "cd-box cd-focus" : "cd-box", attrs }) +
      // the link sits above the card's right end, its baseline eight units up
      '<text class="cd-file" x="' + (box.x + box.w - 2) + '" y="' + (box.y - 8) + '" text-anchor="end" ' +
      'data-lb="cdlib|' + entry.index + '" role="link" tabindex="0"><title>' +
      esc(entry.unit + " · line " + entry.row.def_line + " — its file in the Library") + "</title>" +
      esc(this._linkText(entry)) + "</text>";
  }
}
