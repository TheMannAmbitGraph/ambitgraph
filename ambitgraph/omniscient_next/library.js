/* The OMNISCIENT NEXT library module. Architecture constraints: one view,
   one class, prefixed CSS, public surface only. */
/* THE KIND VOCABULARY IS NOT DECLARED HERE. It arrives in the payload, from
   the one place the engine declares it, and this view reads it (`data.kinds`:
   `callable`, the kinds that are CALLED; `entry_object`, the non-callable
   definitions a reader opens and reads).

   ⛔ DO NOT ADD A LOCAL COPY OR A FALLBACK. A second copy drifts from the
   engine's: it can list kinds no extractor emits and omit callable kinds the
   engine does emit -- which files a callable such as a Swift `init` under
   "Also defined here" while the engine calls it callable. No
   fallback is needed, because a page and its payload are rendered together by
   one engine version (see `render_screen`): this view can never meet a
   payload that predates it. A payload with no `kinds` is therefore a
   hand-built one, and the block below says so rather than inventing roles. */

/* LibraryView — the three-level drill: categories → one
   category's sortable file list → one file's page, with a jump
   to the Graph at every level.

   What it encapsulates: how files are categorised, listed and
   paged. Categories come from the engine's own family scan
   (data.families and each node's fam); this view only renders
   what the scan decided.

   PUBLIC SURFACE:
     new LibraryView(containerEl, data)
     .onOpenGraph = (fileId) => {}     the Graph→ jumps
     .onOpenDesign = (fileId, line, name) => {}   an object entry's
                                        Design link
     .categories()                      [{key,label,letter,color,count,unlinked}]
     .openCategory(key) / .openFile(id) / .home()
     .destroy() */
"use strict";

class LibraryView {
  constructor(container, data) {
    this.container = container;
    this.data = data;
    this.onOpenGraph = null;
    this.onOpenDesign = null;
    // the engine's kind vocabulary, read once into sets for lookup. Absent
    // only from a hand-built payload, which _definitionsPanel reports
    const vocab = (data && data.kinds) || null;
    this._haveKinds = !!(vocab && vocab.callable && vocab.entry_object);
    this._callableKinds = new Set((vocab && vocab.callable) || []);
    this._entryObjectKinds = new Set((vocab && vocab.entry_object) || []);
    // expanded: the set of function-entry line numbers whose caller fold
    // has been opened on the CURRENT file page; openFile always starts a
    // fresh Set so a new file never inherits another file's open folds
    // diagrams: which chart is open for which function of the CURRENT file
    // page, by the function's own definition line; lastChart is the chart a
    // reader chose most recently, so the next diagram opens on the same one
    this._state = { level: "home", cat: null, file: -1, narrow: "all",
      sort: "fns", expanded: new Set(), diagrams: {}, lastChart: "rails",
      // the file page's own List/Inside switch, and the Inside drawing's
      // own pin state -- both reset whenever a different file opens, so a
      // new page never inherits the last one's focus
      fileView: "list", inside: { focus: null, showAll: false },
      // which of the file page's sections a reader has folded away, by the
      // section's own key; a section absent from this set is open, so a page
      // opens with every section expanded; folding is the reader's choice.
      // ⚠ The word "s-h-o-w-i-n-g" is avoided here deliberately: the page
      // EMBEDS these modules inline, so a comment's words are part of the
      // rendered screen, and a test bans that word from the page. The test's
      // reach is broader than page copy, and that asymmetry is the safe one:
      // a false positive costs a reword, and a false negative lets the banned
      // wording back onto the page.
      collapsed: new Set(),
      // which definitions have their Structure fold open, keyed by the
      // definition's own line; only a definition with an object row has one
      objects: {} };

    // Family table from the engine's scan; an older payload without it falls
    // back to the distinct fam values already stamped on the nodes, so the
    // view still renders (unlabelled, undefined, but never blank).
    this._fams = (data.families && data.families.length) ? data.families
      : Array.from(new Set(data.nodes.map(n => n.fam).filter(Boolean))).map(key => ({
          key, name: key, letter: key[0].toUpperCase(),
          pigment: { light: "#8a8f98", dark: "#8a8f98" }, definition: "",
        }));
    this._byCat = {};
    data.nodes.forEach((n, i) => {
      (this._byCat[n.fam] = this._byCat[n.fam] || []).push(i);
    });
    // the Inside drawing's hover ring: delegated at the container, so it
    // outlives every _render() replacing the pane's own children and never
    // needs attaching again; keyboard focus previews the same ring as a
    // mouse hover
    container.addEventListener("mouseover", e => this._ivHover(e, true));
    container.addEventListener("mouseout", e => this._ivHover(e, false));
    container.addEventListener("focusin", e => this._ivHover(e, true));
    container.addEventListener("focusout", e => this._ivHover(e, false));
    container.addEventListener("click", e => this._click(e));
    // bound to the DOCUMENT, not the container: a click pins a focus and
    // every _renderInPlace() that follows replaces the pinned element,
    // which moves the browser's own activeElement to <body> -- a keydown
    // fired at body never bubbles INTO this container, only up and out of
    // it, so a container-level listener would never see it. Guarded the
    // same way `_heldScroll` guards a document read: a view built with no
    // browser has no document to bind a keyboard shortcut to
    if (typeof document !== "undefined") {
      this._onKeydown = e => this._ivKeydown(e);
      document.addEventListener("keydown", this._onKeydown);
    }
    this._render();
  }
  /* Tear the view down: unbind the page-level key listener the Inside view
   * added, then empty the container.
   * Logic: the listener lives on `document`, which outlives this view, so it
   *   is removed explicitly; the guard keeps a view built with no browser
   *   working.
   * @return: nothing (undefined)
   */
  destroy() {
    if (typeof document !== "undefined" && this._onKeydown) {
      document.removeEventListener("keydown", this._onKeydown);
    }
    this.container.innerHTML = "";
  }

  categories() {
    return this._fams.filter(f => (this._byCat[f.key] || []).length)
      .map(f => {
        const m = this._byCat[f.key];
        // pigment.dark rides in the same row for when the view reads the theme
        return { key: f.key, label: f.name, letter: f.letter, color: f.pigment.light,
                 count: m.length,
                 unlinked: m.filter(i => this.data.nodes[i].d === 0).length };
      });
  }
  openCategory(key) { this._state = {...this._state, level:"cat", cat:key,
    narrow:"all", sort:"fns"}; this._render(); }
  openFile(id) { const i = this.data.nodes.findIndex(n => n.id === id);
    if (i >= 0) { this._state = {...this._state, level:"file", file:i,
      expanded: new Set(), diagrams: {}, objects: {}, fileView: "list",
      inside: { focus: null, showAll: false }}; this._render(); } }
  home() { this._state = {...this._state, level:"home"}; this._render(); }

  _cat(key){ return this._fams.find(f => f.key === key); }

  _click(e) {
    const t = e.target.closest("[data-lb]");
    if (!t) return;
    // split on the FIRST separator only: every other action's argument is
    // an index or a short key, but the copy action carries a filesystem
    // path, and a path may legally contain this separator on a POSIX
    // machine. A plain split would hand the reader a truncated path and
    // look like it had worked.
    const raw = t.getAttribute("data-lb"), cut = raw.indexOf("|");
    const act = cut < 0 ? raw : raw.slice(0, cut);
    const arg = cut < 0 ? "" : raw.slice(cut + 1);
    if (act === "home") this.home();
    else if (act === "cat") this.openCategory(arg);
    else if (act === "file") this.openFile(this.data.nodes[Number(arg)].id);
    else if (act === "graph") { if (typeof this.onOpenGraph === "function")
      this.onOpenGraph(this.data.nodes[Number(arg)].id); }
    // an object entry's link to its class's diagram: the argument is the
    // definition's "line:name", which with the open file's id is the
    // identity the scan gave the class
    else if (act === "design") {
      const colon = arg.indexOf(":");
      if (typeof this.onOpenDesign === "function") {
        this.onOpenDesign(this.data.nodes[this._state.file].id, Number(arg.slice(0, colon)),
          arg.slice(colon + 1));
      }
    }
    // the path a reader takes to their own file manager. The page cannot
    // open a local folder -- a browser refuses a file: navigation from the
    // http origin this product serves on -- so the honest affordance is to
    // hand over the path. The element says "copy path" and does that.
    else if (act === "copy") copyPath(arg, t);
    else if (act === "narrow") { this._state.narrow = arg; this._render(); }
    else if (act === "sort") { this._state.sort = arg; this._renderInPlace(); }
    // a function entry's caller fold: remembers this entry's line so its
    // full caller list stays open across the re-render the click causes
    else if (act === "fnmore") { this._state.expanded.add(Number(arg)); this._renderInPlace(); }
    // a function's diagram: the control opens it on the chart a reader saw
    // last, and closes it again; the strip picks which chart is drawn
    else if (act === "diagram") {
      const line = Number(arg);
      const open = this._state.diagrams[line];
      if (open) delete this._state.diagrams[line];
      else this._state.diagrams[line] = this._state.lastChart;
      this._renderInPlace();
    }
    // a definition's Structure fold, drawn from its object row: the same
    // open-and-close as a function's drawing, keyed by the definition's own
    // line so two definitions never share a state
    else if (act === "schema") {
      const line = Number(arg);
      if (this._state.objects[line]) delete this._state.objects[line];
      else this._state.objects[line] = true;
      this._renderInPlace();
    }
    // a section's own heading folds it away and opens it again; the set
    // holds only what a reader closed, so a page always opens fully shown
    else if (act === "sec") {
      if (this._state.collapsed.has(arg)) this._state.collapsed.delete(arg);
      else this._state.collapsed.add(arg);
      this._renderInPlace();
    }
    else if (act === "chart") {
      const [line, kind] = arg.split(":");
      this._state.diagrams[Number(line)] = kind;
      this._state.lastChart = kind;
      this._renderInPlace();
    }
    // the file page's own List/Inside switch; nothing else in the List
    // markup is touched by choosing either side of it
    else if (act === "fileview") { this._state.fileView = arg; this._renderInPlace(); }
    // the Inside drawing's click-to-pin: a second click on the same node
    // clears it, exactly like every other open/close control on this page
    else if (act === "ivfocus") {
      this._state.inside.focus = this._state.inside.focus === arg ? null : arg;
      this._renderInPlace();
    }
    else if (act === "ivclear") { this._state.inside.focus = null; this._renderInPlace(); }
    else if (act === "ivshowall") {
      this._state.inside.showAll = !this._state.inside.showAll;
      this._renderInPlace();
    }
  }

  /* Handle the file page's keyboard: Escape, and Enter/Space on its controls.
   * Logic: Escape clears a pinned Inside focus; Enter/Space on the List/
   *   Inside switch or an Inside control runs it through `_click` with the
   *   key's own event, so mouse and keyboard share one path; then focus is
   *   handed back to the same control in the re-rendered markup.
   * @param e: the keydown event, from the document-level listener (KeyboardEvent)
   */
  _ivKeydown(e) {
    if (this._state.level !== "file") return;
    const inside = this._state.fileView === "inside";
    const t = closestWithData(e, "lb");
    const held = t && this.container.contains(t) ? t.getAttribute("data-lb") : null;
    // Escape is the one Inside key with no data-lb element behind it
    if (e.key === "Escape") {
      if (!inside || !this._state.inside.focus) return;
      this._state.inside.focus = null;
      this._renderInPlace();
      this._refocus(held);
      return;
    }
    if (e.key !== "Enter" && e.key !== " ") return;
    if (!held) return;
    const cut = held.indexOf("|");
    const act = cut < 0 ? held : held.slice(0, cut);
    // the switch works in either view, so a keyboard alone can reach Inside;
    // every Inside control is a role="button" tab stop that Enter/Space owes
    const insideAct = act === "ivfocus" || act === "ivshowall" || act === "ivclear";
    if (act !== "fileview" && !(inside && insideAct)) return;
    e.preventDefault();
    // the Clear-focus chip is gone once it has run, so focus goes back to
    // the node it unpinned; every other control is still in the new markup
    const next = act === "ivclear" && this._state.inside.focus
      ? "ivfocus|" + this._state.inside.focus : held;
    this._click(e);
    // the re-render replaced the focused element and dropped focus to <body>
    this._refocus(next);
  }

  /* Move keyboard focus to the element carrying `lb` as its data-lb in the
   * pane's current markup, without scrolling: the re-render that preceded
   * this already put the reader's scroll position back.
   * @param lb: the data-lb value to find, or null to do nothing (string or null)
   */
  _refocus(lb) {
    if (!lb) return;
    const el = [...this.container.querySelectorAll("[data-lb]")]
      .find(x => x.getAttribute("data-lb") === lb);
    if (el && typeof el.focus === "function") el.focus({ preventScroll: true });
  }

  /* Preview a node's neighbours while the pointer or keyboard focus is on it.
   * Logic: does nothing while a focus is pinned; otherwise dims every node,
   *   port and edge outside the node's `data-iv-rel` ring, or lifts that dim.
   * @param e: the mouseover/mouseout/focusin/focusout event (Event)
   * @param entering: true on mouseover/focusin, false on mouseout/focusout (bool)
   */
  _ivHover(e, entering) {
    // a pinned focus is drawn by the render from its full relation set; the
    // ring knows only local neighbours, so it must never repaint over a pin
    if (this._state.inside.focus) return;
    const node = e.target.closest(".iv-node, .iv-port");
    if (!node) return;
    const canvas = node.closest(".iv-canvas");
    if (!canvas) return;
    const nodes = canvas.querySelectorAll(".iv-node, .iv-port, .iv-edge");
    if (!entering) {
      nodes.forEach(el => { el.style.opacity = ""; });
      return;
    }
    const selfId = node.getAttribute("data-iv-id");
    // data-iv-rel names what a hover lights: a chip or card carries its
    // always-drawn local neighbours, and a wall port carries the rows it
    // names -- so hovering a port lights those rows though their lines stay
    // hidden until the port is pinned
    const rel = new Set((node.getAttribute("data-iv-rel") || "").split(" ").filter(Boolean));
    nodes.forEach(el => {
      const id = el.getAttribute("data-iv-id");
      if (id) { el.style.opacity = (id === selfId || rel.has(id)) ? "1" : "0.25"; return; }
      // an edge carries its own endpoints rather than one id, so it lights
      // up exactly when either end is the hovered node or one of its ring
      const s = el.getAttribute("data-iv-s"), t = el.getAttribute("data-iv-t");
      const touches = s === selfId || t === selfId || rel.has(s) || rel.has(t);
      el.style.opacity = touches ? "1" : "0.25";
    });
  }

  _render() {
    const s = this._state;
    this.container.innerHTML =
      s.level === "file" ? this._filePage() :
      s.level === "cat"  ? this._catPage()  : this._homePage();
  }

  /* Re-draw the pane WITHOUT moving the reader.

     Rebuilding the pane replaces every element inside it, so the browser has
     nothing left to hold a scroll position against and the view snaps to the
     top. A reader who pressed the name of a chart half-way down the page is
     thrown upwards by it, which reads as the page losing their place.

     The distinction this method exists to draw: opening a DIFFERENT file
     SHOULD start at the top, because it is a new page. Changing what is
     drawn in front of you should not, because it is the same page. Only the
     second kind calls this.

     Steps: read the scroll off both the document and the pane before the
     rebuild -- which of the two actually scrolls depends on the window's
     width -- rebuild, then put both back. */
  _renderInPlace() {
    const held = this._heldScroll();
    this._render();
    this._restoreScroll(held);
  }

  /* The scroll positions worth putting back after a rebuild, or null where
     there is no document to read them from.

     The null is not a defensive wrapper: a page drawn with no document has no
     scroll to keep, so there is nothing to restore and saying so is the honest
     answer. It is what lets the redraw path above run whole on a leg with no
     browser, where the alternative -- faking a document -- would perform the
     arithmetic against elements that cannot scroll and agree with itself about
     the result. */
  _heldScroll() {
    if (typeof document === "undefined") return null;
    const doc = document.scrollingElement || document.documentElement;
    // the scrolling ancestor when the shell gives the pane its own overflow
    const pane = this.container.closest(".sh-pane") || this.container;
    // ⚠ THE ELEMENT THAT ACTUALLY SCROLLS IS THE VIEW'S OWN WRAPPER, and it
    // is INSIDE the container, so the rebuild destroys it and a fresh one
    // takes its place at zero. A click leaves the document and the pane where
    // they were, so restoring only those two puts back numbers that never
    // moved and still loses the reader's place; the wrapper's offset is read
    // here and put back after the rebuild.
    return {doc: doc, pane: pane, wrapTop: this._wrapTop(),
            docTop: doc.scrollTop, paneTop: pane.scrollTop};
  }

  /* Put back what _heldScroll read, after the rebuild has replaced the page. */
  _restoreScroll(held) {
    if (!held) return;
    held.doc.scrollTop = held.docTop;
    held.pane.scrollTop = held.paneTop;
    // the wrapper is found again after the rebuild, never reused across it
    const wrap = this.container.querySelector(".lb-wrap");
    if (wrap) wrap.scrollTop = held.wrapTop;
  }

  /* Where the view's own wrapper is scrolled to, or zero when it does not
     scroll. Read through one place so the restore and any check of it are
     asking the same element the same question. */
  _wrapTop() {
    const wrap = this.container.querySelector(".lb-wrap");
    return wrap ? wrap.scrollTop : 0;
  }

  /* ---- level 1: the measured spine ---- */
  _homePage() {
    const esc = escMarkup;
    const cats = this.categories();
    const totalUnlinked = cats.reduce((a,c)=>a+c.unlinked,0);
    let h = '<div class="lb-wrap">' +
      '<div class="lb-crumb">Library</div>' +
      '<div class="lb-h1">' + countNoun(this.data.nodes.length, "file", "files") + " across " +
        countNoun(cats.length, "kind", "kinds") + "</div>" +
      // the line counts the unlinked files, the figure each kind's row prints:
      // a file that points at others while nothing points at it has an edge
      // and is not in the count, so the line does not call the count the
      // files with no inbound edge
      '<div class="lb-sub">' +
        (totalUnlinked === 0
          ? "No file is unlinked: a static edge starts or ends at every file. "
          : countNoun(totalUnlinked, "file", "files") +
            countWord(totalUnlinked, " is", " are") +
            " unlinked: no static edge starts or ends at " +
            countWord(totalUnlinked, "it", "them") + " — spread over " +
            countNoun(cats.filter(c=>c.unlinked).length, "kind", "kinds") +
            ", said per row below. ") +
        "Kinds come from the engine's own family scan, not from paths.</div>" +
      '<div class="lb-explain">' +
        "Files, definitions and connections are measured from the code alone: no model, no network. " +
        "A line marked EXPLAINED was written by an assistant's model, which was given your code to read. " +
        "A repository's slots hold packages and directories; a directory's slots hold modules and directories (mixed, as siblings); a module's slots hold classes and functions." +
        " A family tile opens its board; every name opens its page." +
        " Every file's page lists what it defines, what each says it does, and which files call its functions.</div>" +
      '<table class="lb-t"><thead><tr><th>Kind</th><th>Reachable / unlinked</th>' +
      '<th class="lb-num">Files</th><th></th></tr></thead><tbody>';
    const max = Math.max(...cats.map(c=>c.count));
    cats.forEach(c => {
      const wired = c.count - c.unlinked;
      const w = Math.max(30, c.count / max * 230);
      h += "<tr data-lb='cat|"+esc(c.key)+"'><td><span class='lb-badge' style='color:"+c.color+";border-color:"+c.color+"'>"+
           esc(c.letter)+"</span>"+esc(c.label)+"</td><td><span class='lb-bar' style='width:"+w+"px'>"+
           "<span class='lb-bw' style='flex:"+wired+"'></span>"+
           (c.unlinked?"<span class='lb-bu' style='flex:"+c.unlinked+"'></span>":"")+"</span> "+
           (c.unlinked?"<span class='lb-red'>"+esc(c.unlinked)+" unlinked</span>"
                      :"<span class='lb-ok'>all reachable</span>")+"</td>"+
           "<td class='lb-num'>"+esc(c.count)+"</td>"+
           /* the SECOND place this row writes the key into an attribute; the
              first is the row element above; both are escaped, since escaping
              one alone leaves the control that opens the page unescaped */
           "<td><span class='lb-open' data-lb='cat|"+esc(c.key)+"' role='button' tabindex='0'>Open →</span></td></tr>";
    });
    return h + "</tbody></table>" + this._runLimitsPanel() + "</div>";
  }

  /* What the whole run did not reach, said once on the home and never on a
     file page: first the call_limits sentences exactly as the payload wrote
     them, then the run's own reading reach. A function shown with no callers
     has to be read against that reach -- otherwise a bounded zero reads as a
     measured one -- and the home is where a reader meets it before opening
     any file. A run that recorded neither draws nothing at all. */
  _runLimitsPanel() {
    const esc = escMarkup;
    const limits = this.data.call_limits || [];
    const reach = this.data.read_coverage || {};
    if (!limits.length && !reach.known) return "";
    let h = '<div class="lb-sec">What this run did not reach</div>';
    // each row carries its own sentence and the lanes it belongs to. The page
    // states the run's limits, it never composes them, so a lane's wording
    // cannot drift here; the home shows every row, whatever its scope
    limits.forEach(row => {
      h += '<div class="lb-sub">' + esc(row.sentence) + "</div>";
    });
    if (reach.known) {
      h += '<div class="lb-sub">This scan did not read ' +
        countNoun(reach.excluded || 0, "file", "files") +
        " that its own bounds left out";
      if (reach.bounds && reach.bounds.length) {
        // each bound named with what it cost, most costly order as recorded
        h += ": " + reach.bounds.map(b =>
          esc(b.description || b.bound) + " (" + b.excluded + ")").join(" · ");
      }
      h += ".</div>";
    }
    return h;
  }

  /* ---- level 2: one category, sortable ---- */
  _catPage() {
    const esc = escMarkup, N = this.data.nodes, s = this._state;
    const fam = this._cat(s.cat);
    const key = fam.key, label = fam.name, letter = fam.letter, color = fam.pigment.light;
    let idxs = (this._byCat[key] || []).slice();
    const unl = idxs.filter(i => N[i].d === 0).length;
    // FUNCTIONS counts the CALLABLES, not `sy` (every symbol) and not the
    // length of the entry list. All three numbers differ and each answers a
    // different question: `sy` is everything the scan read, the entry list is
    // everything the page draws an entry for -- which now includes the shapes
    // -- and this is how much of the family is callable. Counting the entry
    // list here would put a class under the word "functions", which is the
    // thing the word is doing the work of saying it is not.
    const fns = idxs.reduce(
      (a,i)=>a+N[i].fns.filter(r=>this._callableKinds.has(r.kind)).length,0);
    if (s.narrow === "unlinked") idxs = idxs.filter(i => N[i].d === 0);
    idxs.sort(s.sort === "name"
      ? (a,b)=>N[a].id.localeCompare(N[b].id)
      : (a,b)=>N[b].fns.length - N[a].fns.length);
    let h = '<div class="lb-wrap">' +
      '<div class="lb-crumb"><span data-lb="home|" class="lb-link" role="button" tabindex="0">Library</span> › ' + esc(label) + "</div>" +
      '<div class="lb-h1"><span class="lb-badge" style="color:'+color+';border-color:'+color+'">'+letter+"</span>"+esc(label)+"</div>" +
      (fam.definition ? '<div class="lb-sub">'+esc(fam.definition)+"</div>" : "") +
      '<div class="lb-stats"><span>FILES<b>'+(this._byCat[key]||[]).length+"</b></span>" +
      "<span>FUNCTIONS<b>"+fns+"</b></span>" +
      "<span>WIRED<b class='lb-okc'>"+((this._byCat[key]||[]).length-unl)+"</b></span>" +
      "<span>UNLINKED<b class='lb-redc'>"+unl+"</b></span></div>" +
      '<div class="lb-narrow">NARROW BY ' +
      '<span class="lb-chip'+(s.narrow==="all"?" lb-on":"")+'" data-lb="narrow|all" role="button" tabindex="0">All '+(this._byCat[key]||[]).length+"</span>" +
      '<span class="lb-chip'+(s.narrow==="unlinked"?" lb-on":"")+'" data-lb="narrow|unlinked" role="button" tabindex="0">Unlinked only · '+unl+"</span>" +
      '<span class="lb-dim" style="margin-left:auto">SORT</span>' +
      '<span class="lb-chip'+(s.sort==="fns"?" lb-on":"")+'" data-lb="sort|fns" role="button" tabindex="0">Entries, most first</span>' +
      '<span class="lb-chip'+(s.sort==="name"?" lb-on":"")+'" data-lb="sort|name" role="button" tabindex="0">Name</span></div>' +
      '<table class="lb-t"><thead><tr><th>#</th><th>File</th><th>Folder</th>' +
      // "Inbound edges", not "Inbound": the number under it is the run's own
      // inbound figure, which counts edge ROWS -- an include and a call from
      // one neighbour are two. A bare "Inbound" reads as files beside a file
      // page that teaches the reader the two differ.
      // "Entries", not "Fns": the number under it is how many entries the
      // file's page lists, and a file's page lists the shapes it defines
      // beside its functions -- a column headed "Fns" over a count that
      // includes eighteen classes is the label saying one thing while the
      // figure counts another
      '<th class="lb-num">Entries</th><th class="lb-num">Lines</th><th class="lb-num">Inbound edges</th>' +
      "<th>State</th><th></th></tr></thead><tbody>";
    idxs.slice(0, 60).forEach((i, k) => {
      const n = N[i];
      h += "<tr data-lb='file|"+i+"'><td class='lb-dim'>"+(k+1)+"</td>" +
        "<td><span class='lb-mono lb-link' data-lb='file|"+i+"' role='button' tabindex='0'>"+esc(n.id.split("/").pop())+"</span></td>" +
        "<td class='lb-dim'>"+esc(n.id.split("/").slice(0,-1).join("/")||"—")+"</td>" +
        "<td class='lb-num'>"+n.fns.length+"</td><td class='lb-num'>"+(n.ln||"—")+"</td>" +
        "<td class='lb-num'>"+(n.in||"—")+"</td>" +
        "<td>"+(n.d>0?"<span class='lb-ok'>✓ wired</span>":"<span class='lb-red'>● unlinked</span>")+"</td>" +
        "<td><span class='lb-open' data-lb='graph|"+i+"' role='button' tabindex='0'>Graph →</span></td></tr>";
    });
    h += "</tbody></table>";
    if (idxs.length > 60) h += '<div class="lb-sub">Showing 60 of '+idxs.length+" — sorted "+(s.sort==="fns"?"by entry count":"by name")+".</div>";
    return h + "</div>";
  }

  /* What the run recorded about this file, in the reader's own words where
     there are any: the file's opening words, the documents sitting beside it,
     and the sentence the graph already knows. Every line here is read from
     the payload's explanation block — nothing is re-derived on the screen,
     which is how one fact becomes two tellings that drift.

     The two ABSENCES are deliberately two different sentences. `own` as an
     empty string means the scan read this language and the file opened with
     nothing: a claim about the reader's code. `own` missing entirely means
     the scan has no reader for this language, which is a gap of ours and is
     said as one — the same sentence for both would tell every Go, Ruby, C#,
     Rust, Kotlin and Swift reader something false about their own file. */

  /* What this file IS, above the list of what is in it.

     A LIST IS AN INVENTORY; A READER WANTS A BRIEFING. The sections below
     answer "what is in this file" one row at a time, which is the right
     answer for someone already holding the codebase in their head and the
     wrong one for everybody else. This panel answers "what is this file for,
     and how do its parts fit together" before the rows begin.

     THE CARD IS A GENERATED LINE. The file's card is a line a model wrote
     about the file, and it is drawn by the same renderer and under the same
     mark as every generated line on this page, because a reader deciding how
     much weight to give a sentence needs to know who wrote it.

     Nothing here is drawn when the payload carries no brief, so a page with
     nothing to say stays silent rather than printing an empty frame.
     @param n: the file's node, carrying `brief` and `explained_by` when set (object)
     @return: the panel's markup, or "" (string) */
  _briefPanel(n) {
    const brief = n.brief;
    if (!brief) return "";
    return '<div class="lb-brief">' +
      this._explainedLine(brief.explained, n.explained_by) + "</div>";
  }

  /* One line a model wrote about the code, under the EXPLAINED mark, or
     nothing when there is no line.

     WHO WROTE THIS LINE IS PART OF THE LINE. Words read out of the code are a
     measurement; words a model wrote about the code are a reading of it, and
     a reader deciding whether to trust a sentence needs to know which one
     they are looking at without hunting for a footnote. The code's own words
     carry no mark because they are the page's default; generated words always
     carry one, and its hover text says the code's author did not write them.

     A NAMED PRODUCER IS QUOTED, NEVER CREDITED. The producer a file's results
     name is that results file's own claim -- the answering side may write any
     name there -- so the hover text quotes it as what the results file names,
     never as who wrote the line. The two hover texts are the pair of
     constants below and nowhere else.

     THIS IS THE ONE RENDERER OF GENERATED WORDS. The definition entries and
     the brief panel all draw through it, so the mark cannot read one way in
     one place and another way in the next. The line and the quoted producer
     are untrusted text and are escaped whole; no span of either is ever drawn
     as markup or as code.
     @param text: the accepted line, or nothing (string or undefined)
     @param by: the producer the file's results name, or nothing
         (string or undefined)
     @return: the line's markup, or "" (string) */
  _explainedLine(text, by) {
    if (!text) return "";
    const NO_PRODUCER_NAMED = "Not written by the code's author.";
    // the named form ends where the quoted producer is appended
    const PRODUCER_NAMED = "Not written by the code's author · its results file names ";
    const who = by ? PRODUCER_NAMED + by : NO_PRODUCER_NAMED;
    return '<div class="lb-fn-doc lb-explained">' +
      '<span class="lb-written-by" title="' + escMarkup(who) + '">EXPLAINED</span>' +
      escMarkup(text) + "</div>";
  }

  /* ---- how a file's definitions are classified ----

     TWO AXES, KEPT APART. What a thing IS -- a class, a function, a constant
     -- is one question; how it is REACHED -- called from another file, called
     only here, called by nothing this scan saw -- is a different one. A page
     that split on REACH and labelled the result with a KIND's word would name
     classes "Functions" and put others under "Also defined here", so a
     reader counting the file's own classes would find two numbers and
     neither would be the total.

     KIND GROUPS THE LIST. REACH ANNOTATES IT. Whether something is called is
     a fact ABOUT a definition, never a separate species of one, and it is
     already stated on every entry and counted in every section's own line. */

  /* The family a kind belongs to, so a map of many languages groups the same
     idea under one word: a Python class, a Go struct and a TypeScript
     interface all DECLARE A SHAPE and belong together, while the entry itself
     still shows the language's own word.

     The third branch is a warning sign, not a routine case: every kind the
     engine puts in `fns` is in one of the two sets it declares, and a test
     holds that partition. A kind arriving here unclassified means the payload
     and this view disagree about the vocabulary, so it keeps its own name
     rather than being forced into a family it may not belong to. */
  _kindFamily(kind) {
    if (this._entryObjectKinds.has(kind)) return "objects";
    if (this._callableKinds.has(kind)) return "functions";
    return kind || "other";
  }

  /* What to call a family: its own heading word. */
  _familyNoun(family) {
    if (family === "objects") return "Objects";
    if (family === "functions") return "Functions";
    // an unknown kind names itself, in the plural pluralOf (escape.js) gives its
    // own word: a heading drawn before its number, so its plural does not
    // follow the count
    const plural = pluralOf(family);
    return plural.charAt(0).toUpperCase() + plural.slice(1);
  }

  /* Every definition in a file, grouped by family, in a stable order so a
     file does not reorder its own sections between runs. Returns a list of
     [family, rows] with the families a file actually has and no others. */
  _byFamily(rows) {
    const all = rows || [];
    const groups = new Map();
    all.forEach(row => {
      const family = this._kindFamily(row.kind);
      if (!groups.has(family)) groups.set(family, []);
      groups.get(family).push(row);
    });
    const order = ["objects", "functions"];
    const known = order.filter(f => groups.has(f));
    // anything the order does not name follows it, alphabetically
    const rest = [...groups.keys()].filter(f => !order.includes(f)).sort();
    return known.concat(rest).map(family => [family, groups.get(family)]);
  }

  /* One family's line of figures, every count naming the set it counted,
     returned as a list so the caller can draw each figure whole.

     ⚠ A COUNT WHOSE POPULATION IS UNSTATED IS READ AGAINST THE WRONG ONE.
     "Documented 6" alone gets checked against a file's own total and reads as
     a systematic miss. Each figure here says "of N", and the reach figures sum
     to the same N, so a reader can reconcile the section against the source.

     ⚠ THE REACH FIGURES ARE WITHHELD FROM A FAMILY OF DEFINITIONS, and the
     reason is the COMPLEMENT, not the count. A definition does carry the
     callers the engine resolved for its name — a class is constructed — but
     only where that name belongs to it alone in the file; where a name is
     shared, the engine's answer cannot be attributed and the row is given
     nothing. A definition nothing constructs is given nothing too, since only
     a caller the engine found is ever attached to one. So "Called from other
     files N" would be a floor rather than a figure, and a row given nothing
     could be either kind, so neither of the other two figures could count it
     truthfully.

     ⚠ IN A FAMILY OF CALLABLES EACH ROW IS COUNTED BY WHAT ITS OWN ENTRY
     SAYS, never as a remainder, and all three reach figures are about OTHER
     files. "Not called from other files" counts the rows the scan looked for
     callers of in other files and found none, where no other file of the
     same language defines the name: each such row's entry says so, or, on a
     test file, the note above the sections says once that the test runner
     calls them. A row used inside its own file is among them. Every other
     row without a caller goes under "Calls not traced": a kind its language
     does not trace, a name its lane holds back, a name too short to trace, a
     later row of a same-name group (its calls are counted at the group's
     first row), or a name other files of its language define too, whose
     calls by that name alone are not linked to any of them. The three
     figures still sum to the family's total, and the third is drawn only
     when some row went untraced.

     "Documented N of M" stays either way: every row carries its own words or
     does not, and nothing about that is attributed. */
  _familyFigures(rows, fnNote) {
    const total = rows.length;
    const documented = rows.filter(r => r.doc).length;
    const fromElsewhere = rows.filter(r => r.callers && r.callers.length).length;
    // the rows looked for in other files with none found, whose name no other
    // file of the same language defines
    const notCalled = rows.filter(r =>
      r.callers && !r.callers.length && !r.ambiguous_definers).length;
    const callTargets = rows.filter(r => this._callableKinds.has(r.kind)).length;
    const figures = ["Documented " + documented + " of " + total];
    // only where every row counted could have had callers found for it
    if (!fnNote && total && callTargets === total) {
      const notTraced = total - fromElsewhere - notCalled;
      figures.push("Called from other files " + fromElsewhere);
      figures.push("Not called from other files " + notCalled);
      if (notTraced) figures.push("Calls not traced " + notTraced);
    }
    // the kinds inside a family, when it holds more than one of them
    const kinds = {};
    rows.forEach(r => { if (r.kind) kinds[r.kind] = (kinds[r.kind] || 0) + 1; });
    if (Object.keys(kinds).length > 1) {
      figures.push(Object.keys(kinds).sort()
        .map(k => k + " " + kinds[k]).join(", "));
    }
    return figures;
  }

  /* One foldable section heading.

     Every section of a file page opens and closes by its own heading, so a
     reader meets ONE idiom instead of a control invented per panel. The
     marker is the pair the function entries already use: pointing down when
     the section is open, right when it is folded. The label is markup, not
     text, because two of the callers pass a count inside a span; a caller
     passing a reader's string escapes it itself.

     Returns the heading alone. Whether a body follows is the caller's to
     decide, since only the caller knows what its body costs to build. */
  _sectionHead(key, label) {
    const open = !this._state.collapsed.has(key);
    return '<div class="lb-sec lb-fold" data-lb="sec|' + key + '" ' +
      markupAttrs({role: "button", tabindex: 0, "aria-expanded": open}) + '>' +
      '<span class="lb-fold-mark">' + (open ? "▾" : "▸") + "</span>" +
      label + "</div>";
  }

  /* True when a reader has folded this section away, so a caller can skip
     building a body nobody will see. */
  _folded(key) { return this._state.collapsed.has(key); }

  _explainPanel(n) {
    const esc = escMarkup, ex = n.ex || {};
    let h = this._sectionHead("summary", "Summary");
    if (this._folded("summary")) return h;
    if (ex.own) h += '<div class="lb-quote">' + esc(ex.own) + "</div>";
    else if (ex.own === "") h += '<div class="lb-sub">No opening words written</div>';
    else h += '<div class="lb-sub">Opening words not read for this language</div>';
    const docs = ex.docs || [];
    if (docs.length) {
      // named, never linked: a document is not a unit and has no page here
      h += '<div class="lb-subhead">DOCUMENTS BESIDE IT · ' + docs.length + "</div>";
      h += '<div class="lb-chips">';
      // the document's own NAME, and only that. The producer returns
      // documents from this file's OWN folder and looks nowhere else, so
      // every chip's folder is the path the heading above has already
      // drawn: printing it again would repeat one absolute path once more
      // for every document the folder holds.
      docs.forEach(d => {
        h += "<span class='lb-doc'><span class='lb-mono lb-doc-name'>" +
             esc(d.split("/").pop()) + "</span></span>"; });
      h += "</div>";
    }
    // The payload's graph sentence (`ex.graph`, "N files import or call this
    // one; it reaches M files") is NOT drawn: it is prose for two numbers the
    // COUNTS panel beside it already states as "files pointing at it" and
    // "files it points at", and the CHARACTERISTICS panel already marks an
    // isolated file as unlinked. A sentence that repeats a panel earns nothing
    // and reads as filler. The payload keeps `ex.graph`, since tests read it
    // there.
    return h;
  }

  /* The file page's List/Inside switch: a plain chip pair in the page's own
   * toggle idiom, the one element the List side of the page gains.
   * @return: the switch's markup (string)
   */
  _fileViewSwitch() {
    const view = this._state.fileView;
    return '<div class="lb-view-switch">' +
      '<span class="lb-chip' + (view === "list" ? " lb-on" : "") + '" data-lb="fileview|list" ' +
      'role="button" tabindex="0">List</span>' +
      '<span class="lb-chip' + (view === "inside" ? " lb-on" : "") + '" data-lb="fileview|inside" ' +
      'role="button" tabindex="0">Inside</span></div>';
  }

  /* The Inside drawing for the open file, in place of the definitions panel
   * List draws. A fresh InsideView per render holds nothing but the payload
   * reference, so the drawing's pin state stays where every other fold on
   * this page lives, in `this._state`.
   * @param n: the open file's own payload node (object)
   * @param fileIndex: that file's index into data.nodes (number)
   * @return: the Inside pane's markup (string)
   */
  _insidePanel(n, fileIndex) {
    return new InsideView(this.data).render(n, fileIndex, this._state.inside);
  }

  /* The definitions floor: one entry per definition a reader opens -- its
     functions and the shapes they work with (node.fns) -- plus a compact
     "Also defined here" list (node.others) for what is named but not
     opened, so every symbol the header counts appears on the page, under
     its own words rather than as a bare name chip.

     Steps: a file with neither fns nor others says so in one sentence and
     stops there (no empty list is ever drawn). Otherwise: one section per
     family, each with its own summary line counted straight from the rows,
     the file-level fn_note sentence when the payload carries it, one entry
     per row in source order drawn in the shape its KIND calls for, the
     unattributed-calls line when the payload carries any, then the
     "Also defined here" list. */
  _definitionsPanel(n) {
    const esc = escMarkup;
    // a payload with no kind vocabulary cannot be given roles, and guessing
    // them would let this view and the engine disagree about a row's shape
    if (!this._haveKinds) {
      return '<div class="lb-sub">This page cannot list what the file ' +
        "defines: the payload carries no kind vocabulary.</div>";
    }
    if (!n.fns.length && !n.others.length) {
      // THE CONDITION is that NEITHER `fns` NOR `others` carries a row, which
      // is not the same as the file having no symbols: a row can arrive under
      // `others` alone, and that case renders the normal block below.
      // The figure is said ONCE -- the heading carries the count and the
      // sentence beneath it carries the fact -- so the same zero is never
      // given twice in two different wordings.
      // `_unattributedLine(n)` is called on this path too, because a file
      // whose definitions were not read can have calls recorded against it
      // all the same: the empty state says so rather than going quiet about
      // them, which would read tidier and be less true.
      return '<div class="lb-sec">Definitions · 0</div>' +
        '<div class="lb-sub">The scan read no definitions in this file.</div>' +
        this._unattributedLine(n);
    }
    // one section per family, each folding on its own and each carrying the
    // figures for its own rows; the key is the family so a reader's folds
    // survive a re-render
    let h = "";
    // THERE IS NO FILE-LEVEL SUMMARY LINE: _familyFigures states each count's
    // POPULATION per family ("Documented 6 of 12"), where a bare "Documented
    // 12" is checked against the file's own total and read as a systematic
    // miss. A stated population also lets a zero be printed rather than
    // suppressed -- "Documented 0 of 12" says what "Documented 0" cannot.
    // the lane's own limits and the test-file note are said ONCE here, ABOVE
    // the family sections rather than inside the loop: both are facts about
    // the file, not about any one family of definitions in it, and printing
    // them per family would repeat one fact as many times as the file has
    // kinds of thing in it
    if (n.lane_note) h += '<div class="lb-sub">' + esc(n.lane_note) + "</div>";
    if (n.test_note) h += '<div class="lb-sub">' + esc(n.test_note) + "</div>";
    h += this._noDiagramNote(n);
    // ⛔ THE ENTRY BUILDER IS CHOSEN BY A ROW'S KIND, read against the
    // engine's vocabulary, and there are THREE shapes, not two. Each of the
    // cheaper signals costs something real:
    //   WHICH LIST A ROW CAME FROM does not say whether it is callable.
    //   `fns` holds callables AND the definitions a reader opens, so drawing
    //   every `fns` row through the function builder costs each definition
    //   the `data-def` anchor its own section link needs.
    //   ITS FAMILY mis-sorts an unusual callable. A callable kind the family
    //   vocabulary does not name falls outside the "functions" family, and a
    //   family-keyed builder draws it as a declaration -- a Java function,
    //   for one.
    //   AND DRAWING A DEFINITION AS THE COMPACT ROW costs it its structure:
    //   `_defEntry` is one line and carries no fold, so a class drawn there
    //   loses the control that says what it inherits and what it declares.
    //   That is why `_objectEntry` exists rather than a wider `_defEntry`.
    // Kind is subject to none of them: it is what the engine itself sorted on.
    this._byFamily(n.fns || []).forEach(([family, rows]) => {
      const key = "kind:" + family;
      h += this._sectionHead(key, this._familyNoun(family) + " · " + rows.length);
      if (this._folded(key)) return;
      // each figure in its own unbreakable span: the line has a fixed width,
      // so a long one wraps between figures, never between a label and its number
      h += '<div class="lb-sub">' + this._familyFigures(rows, n.fn_note)
        .map(figure => '<span class="lb-fig">' + esc(figure) + "</span>")
        .join(" · ") + "</div>";
      if (n.fn_note) h += '<div class="lb-sub">' + esc(n.fn_note) + "</div>";
      // the key the drawings are read with, once, and only while one is open
      if (Object.keys(this._state.diagrams).length) h += CodeCharts.legend();
      rows.forEach(row => {
        h += this._callableKinds.has(row.kind)
          ? this._fnEntry(row, n) : this._objectEntry(row, n);
      });
    });
    // everything the scan listed as a definition rather than a callable, in
    // ONE section, so the heading is said once however many kinds it holds
    const other = n.others || [];
    if (other.length) {
      const key = "others";
      h += this._sectionHead(key, "Also defined here · " + other.length);
      if (!this._folded(key)) {
        other.forEach(row => { h += this._defEntry(row); });
      }
    }
    return h + this._unattributedLine(n);
  }


  /* The one line naming the files whose calls reach this file without
     matching anything it lists, or nothing when there are none.

     IT SAYS LISTED DEFINITIONS, NOT FUNCTIONS. The producer builds this
     remainder by subtracting the callers carried by EVERY row in the entry
     list, and a definition carries them too wherever its name was its own.
     So the word has to cover the whole entry list: saying "functions" would
     promise the shapes went unchecked, when a call accounted for by a class
     has already been subtracted here. */
  _unattributedLine(n) {
    if (!n.unattributed || !n.unattributed.length) return "";
    return '<div class="lb-sub">Calls that reach this file under names ' +
      "none of its listed definitions account for: " +
      this._callerLinks(n.unattributed) + "</div>";
  }

  /* Each [node index, sites] pair as a link to that file's page, named by
     the file's distinguishing label with its site count, joined by dots. */
  _callerLinks(pairs) {
    return pairs.map(([idx, sites]) =>
      '<span class="lb-fn-caller lb-link" data-lb="file|' + idx +
      '" role="button" tabindex="0">' + escMarkup(this.data.nodes[idx].label) +
      " ×" + sites + "</span>").join(" · ");
  }

  /* A non-empty "own words" line (a definition's or an "also defined"
     row's own doc), or nothing at all -- shared by every entry kind so
     an empty doc never prints as an empty div on any. The doc is
     escaped first, then any backtick-delimited span within it is marked
     as code, so a span can never smuggle markup past the escape. These
     are always the author's words: a line a model wrote travels on its
     own field and is drawn by `_explainedLine`, never here. */
  _ownWords(doc) {
    if (!doc) return "";
    return '<div class="lb-fn-doc">' + this._markCode(escMarkup(doc)) + "</div>";
  }

  /* Where the file actually sits, under the heading that names it: the
     scan's own root joined to the file's folder, as ONE whole path and as
     a link that opens it. A repo-relative fragment costs a reader a
     lookup, which is the whole reason this line exists. A run whose
     payload carries no root draws nothing rather than half a path. */
  _whereLine(n) {
    const esc = escMarkup;
    // where the file lives is asked of the one module that answers it, so
    // this line and the Graph's seed card can never disagree about a path
    const where = fileFolder(this.data.root, n.id);
    if (!where) return "";
    // The path is the deliverable and it is DRAWN, whole. The click copies
    // it; it does not open it, and nothing here says otherwise -- a served
    // page cannot open a local folder at all (a browser refuses a file:
    // navigation from an http origin, measured: "Not allowed to load local
    // resource"), so a link promising to open one is a promise the product
    // cannot keep wherever it actually serves.
    return '<div class="lb-where"><span class="lb-mono lb-copy" ' +
      'data-lb="copy|' + esc(where.path) + '" role="button" tabindex="0" ' +
      'title="copy this path">' + esc(where.path) +
      '</span><span class="lb-copy-hint">copy path</span></div>';
  }

  /* Marks a backtick-delimited span of already-escaped text as inline
     code: double backticks first, so a double-backtick pair is never
     read as two empty single-backtick pairs, then any remaining single
     backticks. No backtick character survives either pass. */
  _markCode(escaped) {
    return escaped.replace(/``([^`]+)``/g, '<span class="lb-mono">$1</span>')
                  .replace(/`([^`]+)`/g, '<span class="lb-mono">$1</span>');
  }

  /* One function's entry: its signature and line (the data-fn hook every
     test scopes to), its own words when it wrote any -- else the line a
     model wrote for it, under its mark, else nothing -- then whichever
     caller sentence its row's state calls for. */
  _fnEntry(row, node) {
    const esc = escMarkup;
    return '<div class="lb-fn" data-fn="' + esc(row.line) + '">' +
      '<div class="lb-fn-sig"><span class="lb-mono">' + esc(row.sig) +
      '</span><span class="lb-dim">line ' + esc(row.line) + "</span></div>" +
      (this._ownWords(row.doc) || this._explainedLine(row.explained, node.explained_by)) +
      this._insideLine(row) +
      this._fnCallerParts(row, node).join("") +
      this._diagram(row) +
      this._schema(row) +
      "</div>";
  }

  /* Where a function is used inside its OWN file, which the cross-file
     caller sentence never covers: a function can be the busiest thing in a
     module and still be called from nowhere else, and a page that said only
     "no other file" would read as dead code. Prints the count, then each
     calling function with its own tally, most uses first as the payload
     ordered them. A row the lane never counted carries no inside key at all
     and draws nothing -- a zero here would claim a look that never
     happened. */
  _insideLine(row) {
    const inside = row.inside;
    if (!inside || !inside.sites) return "";
    // one use reads "once", every other count its number and "times"
    let h = '<div class="lb-fn-inside">Used ' +
      countWord(inside.sites, "once", countNoun(inside.sites, "time", "times")) + " inside this file";
    if (inside.by && inside.by.length) {
      // each [calling function, times] pair as its own name and tally
      h += " — " + inside.by.map(pair =>
        '<span class="lb-mono">' + escMarkup(pair[0]) + "</span> ×" +
        pair[1]).join(" · ");
    }
    return h + ".</div>";
  }

  /* The drawing of one function's own structure, closed until a reader
     opens it.

     Steps: a run that recorded no shape for this function offers no
     control at all -- an empty drawing is worse than none. Otherwise the
     entry carries a control that opens it, and once open, a strip of
     chart names with the chosen one drawn below. Which chart is chosen is
     remembered per function, so opening a second function does not undo
     the first reader's choice. */
  _diagram(row) {
    const shape = this._shapeOf(row);
    if (!shape) return "";
    const open = this._state.diagrams[row.line];
    if (!open) {
      return '<div class="lb-fn-callers"><span class="lb-fn-more lb-link" ' +
        'data-lb="diagram|' + escMarkup(row.line) + '" role="button" tabindex="0">' +
        "▸ Diagram</span></div>";
    }
    const tabs = CodeCharts.kinds().map(kind =>
      '<span class="lb-chip' + (kind.key === open ? " lb-on" : "") +
      '" data-lb="chart|' + escMarkup(row.line) + ":" + kind.key + '" role="button" ' +
      'tabindex="0" title="' + escMarkup(kind.note) + '">' +
      escMarkup(kind.label) + "</span>").join("");
    return '<div class="lb-fn-diagram">' +
      '<div class="lb-narrow">' + tabs +
      '<span class="lb-fn-more lb-link" data-lb="diagram|' + escMarkup(row.line) +
      '" role="button" tabindex="0">▾ Close</span></div>' +
      CodeCharts.draw(open, shape) + "</div>";
  }

  /* One definition's Structure fold: what it is made of, closed until a
   * reader opens it.
   * Logic: a definition with no recorded object row offers no control, since
   *   an empty fold is worse than none; a closed one carries the control; an
   *   open one draws ObjectCard's card for it, listing every field, value and
   *   method -- the one card drawer, so one object is drawn one way.
   * @param row: one node.fns row of the open file (object)
   * @return: the fold's markup, or "" (string)
   */
  _schema(row) {
    const objRow = ObjectCard.rowFor(this.data.nodes[this._state.file], row);
    if (!objRow) return "";
    if (!this._state.objects[row.line]) {
      return '<div class="lb-fn-callers"><span class="lb-fn-more lb-link" ' +
        'data-lb="schema|' + escMarkup(row.line) + '" role="button" tabindex="0">' +
        "▸ Structure</span></div>";
    }
    return '<div class="lb-fn-diagram">' +
      '<div class="lb-narrow"><span class="lb-fn-more lb-link" ' +
      'data-lb="schema|' + escMarkup(row.line) + '" role="button" tabindex="0" ' +
      '>▾ Close</span></div>' +
      ObjectCard.render(objRow) + "</div>";
  }

  /* The one sentence that says why a file's functions carry no Diagram, or
   * nothing when every function carries one or the file defines none.
   * Logic: four causes, each in its own words: the run carries no function
   *   structure at all (the payload names no shaped languages, by carrying no
   *   list or an empty one, since a lane that read no language read no
   *   function's structure); the file's
   *   language is not among the languages the run read function structure
   *   for, which are named from the payload's own list; the run read the
   *   language but not this file, said in the words of the reason the
   *   payload carries (`_notReadWords`); or the run read the file and some of
   *   its functions still have no structure at their line, said with how
   *   many, and with the structures the scan set aside, by cause, when it
   *   set any aside.
   * @param n: the open file's payload node (object)
   * @return: the sentence's markup, or "" (string)
   */
  _noDiagramNote(n) {
    const callable = (n.fns || []).filter(row => this._callableKinds.has(row.kind));
    if (!callable.length) return "";
    const languages = this.data.shapes_languages;
    let words = "";
    if (!Array.isArray(languages) || !languages.length) {
      words = "This run recorded no function structure, so no function carries a Diagram.";
    } else if (!("shapes" in n)) {
      // the list names the languages read for function structure alone; the
      // run reads others for their symbols, so the words say which reading
      words = "Function charts are drawn only for the languages this run read " +
        "function structure for: " + languages.join(", ") + ".";
    } else if (n.shapes_blind) {
      words = this._notReadWords(n.shapes_blind);
    } else {
      words = this._unplacedWords(n, callable);
    }
    return words ? '<div class="lb-sub">' + escMarkup(words) + "</div>" : "";
  }

  /* The sentence for a file of a read language whose function structure the
   * scan could not read, in the plain words of the reason the run recorded.
   * Logic: the reason arrives as the producer's code; each code the page
   *   knows has its own sentence, and any other states only that the
   *   structure was not read, so no code ever reaches the reader.
   * @param reason: the reason the run recorded for the file (string)
   * @return: the sentence (string)
   */
  _notReadWords(reason) {
    // what each reason the producer records means, said as a fact of this scan
    const sentences = {
      py_parse_error: "This scan could not parse this file as Python, so its functions carry no Diagram.",
      py_unreadable: "This scan could not read this file, so its functions carry no Diagram.",
    };
    return Object.prototype.hasOwnProperty.call(sentences, reason)
      ? sentences[reason]
      : "This scan could not read this file's function structure, so its functions carry no Diagram.";
  }

  /* The sentence for a read file whose functions do not all have a
   * structure at their line, or "" when they all do.
   * Logic: counts the functions with no structure at their definition's
   *   line, then names each refusal the scan counted while matching
   *   structures to definitions, in the order it counts them; a structure
   *   set aside and a function left without one are counted apart, because
   *   one name bound twice is one cause and two functions.
   * @param n: the open file's payload node (object)
   * @param callable: the file's function rows (array)
   * @return: the sentence, or "" (string)
   */
  _unplacedWords(n, callable) {
    const missing = callable.filter(row => !n.shapes[String(row.line)]).length;
    if (!missing) return "";
    // what each refusal the scan counts means, in the order it counts them
    const causes = [
      ["same_name", "of a name bound more than once in one scope"],
      ["orphan", "naming no function this scan listed"],
      ["disagreement", "whose line no longer matches its function's"],
      ["one_line", "on a line that holds two definitions"],
    ];
    const refused = n.shapes_refused || {};
    const named = causes.filter(([key]) => refused[key] > 0)
      .map(([key, meaning]) => refused[key] + " " + meaning);
    const total = causes.reduce((sum, [key]) => sum + (refused[key] || 0), 0);
    const head = missing + " of this file's functions " +
      countWord(missing, "carries", "carry") + " no Diagram";
    if (!total) {
      return head + ", because the scan recorded no structure at " +
        countWord(missing, "its line.", "their lines.");
    }
    return head + "; the scan set aside " +
      countNoun(total, "measured structure", "measured structures") +
      " it could not match to one function for certain: " +
      named.join(", ") + ".";
  }

  /* The shape row the run recorded for one function of the open file, or
     nothing when this run recorded none. The payload carries them on the
     node, keyed by the definition's own line, so a shape can never be
     matched to the wrong function of a same-named pair. */
  _shapeOf(row) {
    const node = this.data.nodes[this._state.file];
    const shapes = node && node.shapes;
    return shapes ? shapes[String(row.line)] : null;
  }

  /* Chooses the caller sentence(s) for one row, in the precedence the page
     contract sets. Each of the first four cases answers alone and returns:
     a name too short for the lane to trace; a row the lane never traced,
     which says which of the two reasons applies; a later row of a same-name
     group, which points back at the line that carries the relationship; and
     a row with no callers key at all (its file carries fn_note), which says
     nothing. Otherwise one caller sentence prints -- the group's shared-name
     sentence, the ordinary caller line, or, when nothing called it, a zero
     sentence that covers BOTH halves where the inside count was measured at
     zero and only the other-files half where it was not -- or where the
     file's own bodies call the name though the count holds none of those
     calls, which for a name the file defines more than once adds that such
     calls are not counted. The zero is left
     out entirely on a test file, whose note has already said it once for the
     whole page. The ambiguity sentence, when the name is ambiguous, follows
     whichever of those printed. Returns an array of ready HTML parts,
     already escaped where they carry payload text. */
  _fnCallerParts(row, node) {
    const esc = escMarkup;
    if (row.short_name_min) {
      return ['<div class="lb-fn-callers">Calls to names shorter than ' +
        esc(row.short_name_min) + " characters are not traced, so no callers " +
        "are listed for this one.</div>"];
    }
    // a row the lane never traced says WHICH reason, and claims nothing else:
    // it has no caller list to be silent about, so a zero sentence here would
    // be the page inventing a measurement the scan never took
    if (row.untraced) {
      if (row.untraced === "kind") {
        return ['<div class="lb-fn-callers">This scan does not trace calls ' +
          "to a " + esc(row.kind) + " in this language, so nothing is " +
          "recorded about what calls it.</div>"];
      }
      return ['<div class="lb-fn-callers">More than one definition answers ' +
        "to this name, so the scan holds it back rather than guess which " +
        "one a call reaches.</div>"];
    }
    // a later row of a same-name group: the payload gives it no caller list
    // at all, because its group's designated row already carries the
    // relationship, and counting it twice would double every such call
    if (row.same_name_of) {
      return ['<div class="lb-fn-callers">Same name as line ' +
        esc(row.same_name_of) + " — see there.</div>"];
    }
    if (!("callers" in row)) return [];
    const group = row.same_name_lines && row.same_name_lines.length >= 2;
    // a test file states once, under the heading, that its runner is the
    // caller; repeating a per-row zero under every test would say the same
    // thing as many times as the file has tests
    const zeroSaidAlready = !!(node && node.test_note);
    const parts = [];
    if (group && row.callers.length) {
      // the call sites are the sentence's subject, so the verb follows them
      parts.push('<div class="lb-fn-callers">' + countNoun(row.sites, "site", "sites") +
        " in " + countNoun(row.callers.length, "file", "files") +
        countWord(row.sites, " calls ", " call ") +
        '<span class="lb-mono">' + esc(row.name) + "</span>, which this file defines " +
        row.same_name_lines.length + " times (lines " + row.same_name_lines.join(", ") +
        ") — the scan cannot tell which.</div>");
    } else if (row.callers.length) {
      parts.push(this._callerLineHTML(row));
    } else if (!row.ambiguous_definers && !zeroSaidAlready) {
      // the file's own bodies call this name although the in-file count
      // holds none of those calls: the count could not see them (a name
      // defined more than once, a function nested in another), so no
      // sentence here says no call came from inside the file
      const unseenInside = row.inside && !row.inside.sites &&
        this._callsByBareName(node, row.name);
      // both halves measured at zero read as ONE sentence, so the reader is
      // never left wondering about the file itself after being told only
      // about the others. A group keeps the other-files wording: its inside
      // use is spoken for at its own designated line, not here
      if (!group && row.inside && row.inside.sites === 0 && !unseenInside) {
        parts.push('<div class="lb-fn-callers">No call to it was ' +
          "recorded — not from another file, and not from inside this " +
          "one.</div>");
      } else if (group && unseenInside) {
        parts.push('<div class="lb-fn-callers">No other file\'s call to ' +
          "it was recorded, and calls inside this file to a name it " +
          "defines more than once are not counted.</div>");
      } else {
        parts.push('<div class="lb-fn-callers">No other file\'s call to ' +
          "it was recorded.</div>");
      }
    }
    if (row.ambiguous_definers) {
      // one file defining the name twice (a Ruby method of two classes) is
      // one definer, and the sentence then speaks of that one file
      parts.push('<div class="lb-fn-callers">Its name is defined in ' +
        countNoun(row.ambiguous_definers, "file", "files") + ", so a call by that name alone " +
        "is not linked to " + countWord(row.ambiguous_definers, "it", "any of them") + ".</div>");
    }
    return parts;
  }

  /* Whether any function body of this file calls `name` by its bare name,
     as the run recorded each body's calls (`node.shapes`). A call written on
     an object is left out: it reaches whatever the object holds, never a
     function by this file's own scope. */
  _callsByBareName(node, name) {
    return Object.values((node && node.shapes) || {}).some(shape =>
      (shape.calls || []).some(call => call.kind === "name" && call.name === name));
  }

  /* The "Called from N files · M sites:" line and its caller links, with
     the eight-caller fold: past the eighth caller a control opens the
     rest, held open by this row's own line in this._state.expanded so
     the re-render the click causes keeps it open. */
  _callerLineHTML(row) {
    const total = row.callers.length;
    const folded = total > 8 && !this._state.expanded.has(row.line);
    // the first eight callers while folded, every caller once opened
    const shown = folded ? row.callers.slice(0, 8) : row.callers;
    let h = '<div class="lb-fn-callers">Called from ' + countNoun(total, "file", "files") +
      " · " + countNoun(row.sites, "site", "sites") + ": " + this._callerLinks(shown);
    if (folded) {
      /* escMarkup and not a method-scope `esc`: this method declares no alias,
         so a bare `esc` would throw a ReferenceError wherever a function has
         more than eight callers. The shared name is in scope everywhere
         the modules are served, so no sink depends on which method holds it. */
      h += ' · <span class="lb-fn-more lb-link" data-lb="fnmore|' + escMarkup(row.line) +
        '" role="button" tabindex="0">and ' + countNoun(total - 8, "more file", "more files") + "</span>";
    }
    return h + "</div>";
  }

  /* One "Also defined here" row: its signature and line (the data-def
     hook), plus its own words when it wrote any. No caller state applies
     here -- only node.fns rows carry it. */
  _defEntry(row) {
    const esc = escMarkup;
    return '<div class="lb-def" data-def="' + esc(row.line) + '">' +
      '<span class="lb-mono">' + esc(row.sig) + '</span>' +
      '<span class="lb-dim">line ' + esc(row.line) + "</span>" +
      this._ownWords(row.doc) +
      "</div>";
  }

  /* One entry object's entry -- a definition a reader opens, listed in the
     main list beside the callables.

     IT IS A SIBLING OF `_fnEntry`, NOT A WIDER `_defEntry`, and the two
     reasons are worth keeping. `_defEntry` is the compact sight: one line
     that says a name exists without spending a reader's attention on it, and
     giving it a foldable detail would make one builder serve two readings
     that want different things. And this entry's detail is not the other's:
     a function's fold is WHO CALLS IT, a definition's is WHAT IT IS BUILT
     FROM -- what it inherits, the fields it declares, the methods it offers.

     It keeps `data-def`, which is the anchor its own section link uses, so
     drawing it in the main list costs it nothing it had in the compact one.

     Its caller sentence is drawn only where the payload carried one. The
     engine records a construction against the class's name, so a class does
     have callers to show — but the payload withholds them wherever anything
     else in the file answers to the same name, since the lookup is by name
     and could not say which row a call meant. No sentence drawn here is
     therefore a call that reached something else, and a row with nothing
     shows nothing rather than a zero. */
  _objectEntry(row, node) {
    const esc = escMarkup;
    return '<div class="lb-fn" data-def="' + esc(row.line) + '">' +
      '<div class="lb-fn-sig"><span class="lb-mono">' + esc(row.sig) +
      '</span><span class="lb-dim">line ' + esc(row.line) + "</span></div>" +
      (this._ownWords(row.doc) || this._explainedLine(row.explained, node.explained_by)) +
      this._madeOfLine(row, node) +
      this._fnCallerParts(row, node).join("") +
      this._schema(row) +
      this._designLink(row, node) +
      "</div>";
  }

  /* One object entry's link to its class's diagram in the Design view, or
   * nothing when the scan recorded no object row for the definition, since
   * then there is no class to draw.
   * @param row: one node.fns row (object)
   * @param node: the open file's payload node (object)
   * @return: the link's markup, or "" (string)
   */
  _designLink(row, node) {
    const objRow = ObjectCard.rowFor(node, row);
    if (!objRow) return "";
    return '<div class="lb-fn-callers"><span class="lb-fn-more lb-link" data-lb="design|' +
      escMarkup(objRow.def_line + ":" + objRow.name) + '" role="button" tabindex="0">Design</span></div>';
  }

  /* What one definition is made of, in one line under its name, or nothing
   * when the scan recorded no object row for it.
   * Logic: the words are ObjectCard's, the module that also draws the card
   *   the Structure fold opens, so this view words no object of its own.
   * @param row: one node.fns row (object)
   * @param node: the open file's payload node (object)
   * @return: the line's markup, or "" (string)
   */
  _madeOfLine(row, node) {
    const objRow = ObjectCard.rowFor(node, row);
    return objRow
      ? '<div class="lb-made-of">' + escMarkup(ObjectCard.summary(objRow)) + "</div>" : "";
  }

  /* ---- level 3: one file ---- */
  _filePage() {
    const esc = escMarkup, N = this.data.nodes, i = this._state.file, n = N[i];
    const key = n.fam;
    const fam = this._cat(key) || { name: key, letter: "?", pigment: { light: "#8a8f98" } };
    const label = fam.name, letter = fam.letter, color = fam.pigment.light;
    /* One row per FILE, not per edge: an include and a call to the same
       neighbour are two edges but one relationship, so the edges into
       (and out of) this file are grouped by the neighbour's node index
       first, each group remembering which kinds it saw and how many call
       sites it carries. Unresolved ("unp") edges are excluded from
       every group. */
    const incByFile = new Map(), outByFile = new Map();
    this.data.edges.forEach(e => {
      if (e.k === "unp") return;
      if (e.t === i) {
        const r = incByFile.get(e.s) || {j:e.s, inc:false, call:false, sites:0};
        if (e.k === "call") { r.call = true; r.sites += e.w; } else { r.inc = true; }
        incByFile.set(e.s, r);
      }
      if (e.s === i) {
        const r = outByFile.get(e.t) || {j:e.t, inc:false, call:false, sites:0};
        if (e.k === "call") { r.call = true; r.sites += e.w; } else { r.inc = true; }
        outByFile.set(e.t, r);
      }
    });
    const inc = [...incByFile.values()], out = [...outByFile.values()];
    let h = '<div class="lb-wrap">' +
      '<div class="lb-crumb"><span data-lb="home|" class="lb-link" role="button" tabindex="0">Library</span> › ' +
      '<span data-lb="cat|'+key+'" class="lb-link" role="button" tabindex="0">'+esc(label)+"</span> › "+esc(n.id.split("/").pop())+"</div>" +
      // the name the run DECIDED for this file, never one this screen
      // shortens for itself: for a file whose basename is its alone the
      // label IS that basename, and for one of two files named alike it
      // carries the folder that tells them apart. A heading that cut the
      // path here would print the same title on both their pages.
      '<div class="lb-h1 lb-mono">'+esc(n.label || n.id)+"</div>" +
      this._whereLine(n) +
      '<div class="lb-sub">'+esc(n.lang||"?")+
      (n.ln?", "+countNoun(n.ln, "line", "lines"):"")+"; the scan read "+countNoun(n.sy, "symbol", "symbols")+"; "+
      countNoun(inc.length, "file", "files")+countWord(inc.length, " points", " point")+" at it.</div>" +
      '<div class="lb-actions"><span class="lb-open lb-primary" data-lb="graph|'+i+'" role="button" tabindex="0">See it on the Graph →</span></div>' +
      this._fileViewSwitch() +
      '<div class="lb-cols"><div class="lb-main">';
    h += this._briefPanel(n);
    h += this._explainPanel(n);
    h += this._state.fileView === "inside" ? this._insidePanel(n, i) : this._definitionsPanel(n);
    h += this._sectionHead("connections",
      'Connections <span class="lb-dim">'+(inc.length+out.length)+"</span>");
    // the whole connections body, built only while the section is open: on a
    // file with many neighbours this is the longest part of the page, which
    // is the reason a reader is given a way to fold it
    if (!this._folded("connections")) {
    h += '<div class="lb-sub" style="margin-bottom:8px">One row per file · counted once</div>';
    // one row per grouped file: its kinds joined -- "include" only when
    // an inc edge exists, the call part only when a call edge exists,
    // its site count the sum of that neighbour's call edges' weights
    const row = r => {
      const m = N[r.j];
      const kinds = [];
      if (r.inc) kinds.push("include");
      if (r.call) kinds.push("calls ×"+countNoun(r.sites, "site", "sites"));
      return "<div class='lb-conn'><span class='lb-mono lb-link' data-lb='file|"+r.j+"' role='button' tabindex='0'>"+
        esc(m.id.split("/").pop())+"</span><span class='lb-dim'>"+esc(m.id)+"</span>"+
        "<span class='lb-dim'>"+kinds.join(" · ")+"</span>"+
        (m.d>0?"<span class='lb-ok'>✓ wired</span>":"<span class='lb-red'>● unlinked</span>")+"</div>";
    };
    /* These two sections and the two counters beside them count FILES,
       agreeing with the header sentence above: a neighbour that both
       includes and calls this one is ONE file in every one of these
       numbers, never counted twice for carrying two kinds of edge. */
    h += '<div class="lb-subhead">FILES POINTING AT IT · '+inc.length+"</div>";
    h += inc.length ? inc.map(row).join("") : '<div class="lb-sub">None resolved</div>';
    h += '<div class="lb-subhead">FILES IT POINTS AT · '+out.length+"</div>";
    h += out.length ? out.map(row).join("") : '<div class="lb-sub">None resolved</div>';
    }
    h += "</div>"; // main
    h += '<div class="lb-side">' +
      '<div class="lb-panel"><div class="lb-subhead">COUNTS</div>' +
      "<div class='lb-kv'><span>lines</span><b>"+esc(n.ln||"—")+"</b></div>" +
      "<div class='lb-kv'><span>symbols</span><b>"+esc(n.sy)+"</b></div>" +
      // the callables among them, not the length of the entry list: that list
      // holds the shapes too, and "functions 4" beside "symbols 4" on a file
      // of two classes and two functions says the file is all function
      "<div class='lb-kv'><span>functions</span><b>" +
        n.fns.filter(r => this._callableKinds.has(r.kind)).length +
        "</b></div>" +
      "<div class='lb-kv'><span>files pointing at it</span><b>"+inc.length+"</b></div>" +
      "<div class='lb-kv'><span>files it points at</span><b>"+out.length+"</b></div></div>" +
      '<div class="lb-panel"><div class="lb-subhead">CHARACTERISTICS</div>' +
      "<div class='lb-chips'><span class='lb-badge' style='color:"+color+";border-color:"+color+"'>"+letter+"</span>" +
      "<span class='lb-sym'>"+esc(n.lang||"?")+"</span>" +
      (n.d>0?"<span class='lb-ok'>✓ wired</span>":"<span class='lb-red'>● unlinked</span>")+"</div>" +
      // the mark above follows n.d, the proven edges at EITHER end of this
      // file, so a file that only points at others is still wired. The
      // sentence speaks of inbound edges alone, so it follows inc, the files
      // with a proven edge ENDING here; an include matched but never proven
      // is in neither
      '<div class="lb-sub" style="margin-top:8px">' +
        (inc.length > 0 ? "Static inbound edge present" : "No static inbound edge") + "</div></div>" +
      "</div></div></div>";
    return h;
  }
}
