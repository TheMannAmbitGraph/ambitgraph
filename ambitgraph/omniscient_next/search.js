/* SearchDrop — the search box's result surface: file rows and
   (symbol · defining file) PAIR rows over the full payload.

   PUBLIC SURFACE:
     new SearchDrop(inputEl, anchorEl, data)
     .onPick = (fileId) => {}     every row resolves to its file
     .first(query) -> fileId|null the Enter path's best hit
     .close()

   Matching contract: SUBSTRING (never prefix),
   CASE-INSENSITIVE (both sides lowered), across EVERY symbol the
   scan named regardless of kind, and a hit always names its
   defining file. Rows cap at SEARCH_ROW_CAP with an explicit
   show-all path. */
class SearchDrop {
  constructor(input, anchor, data) {
    this.onPick = null;
    this._input = input;
    this._data = data;
    this._all = false;
    // one flat entry per (symbol, defining file) — the pair IS the hit
    this._syms = [];
    data.nodes.forEach((n, i) => {
      (n.syms || []).forEach(s => this._syms.push([s, i]));
    });
    this._el = document.createElement("div");
    this._el.className = "sd-drop";
    this._el.hidden = true;
    anchor.appendChild(this._el);
    input.addEventListener("input", () => { this._all = false; this._render(); });
    input.addEventListener("keydown", keyHandler(ESCAPE_KEYS, () => this.close()));
    this._el.addEventListener("click", e => {
      const r = e.target.closest("[data-sd]");
      if (!r) { return; }
      const v = r.getAttribute("data-sd");
      if (v === "all") { this._all = true; this._render(); return; }
      this.close();
      if (typeof this.onPick === "function") {
        this.onPick(this._data.nodes[Number(v)].id);
      }
    });
  }
  close() { this._el.hidden = true; this._all = false; }
  matches(q) {
    q = (q || "").trim().toLowerCase();
    if (!q) { return { q: q, files: [], syms: [] }; }
    const files = [];
    this._data.nodes.forEach((n, i) => {
      if (n.id.toLowerCase().includes(q)) { files.push(i); }
    });
    const syms = this._syms.filter(p => p[0].toLowerCase().includes(q));
    return { q: q, files: files, syms: syms };
  }
  first(q) {
    const m = this.matches(q);
    if (m.files.length) { return this._data.nodes[m.files[0]].id; }
    if (m.syms.length) { return this._data.nodes[m.syms[0][1]].id; }
    return null;
  }
  _render() {
    const SEARCH_ROW_CAP = 12;
    const m = this.matches(this._input.value);
    if (!m.q) { this.close(); return; }
    const rows = [];
    m.files.forEach(i => rows.push(
      '<div class="sd-row sd-file" data-sd="' + i + '" role="button" ' +
      'tabindex="0">' + escMarkup(this._data.nodes[i].id) + "</div>"));
    m.syms.forEach(p => rows.push(
      '<div class="sd-row sd-sym" data-sd="' + p[1] + '" role="button" ' +
      'tabindex="0"><b>' + escMarkup(p[0]) + "</b><span> · " +
      escMarkup(this._data.nodes[p[1]].id) + "</span></div>"));
    if (!rows.length) {
      this._el.innerHTML = '<div class="sd-none">no match for “' +
        escMarkup(m.q) + "”</div>";
      this._el.hidden = false;
      return;
    }
    let shown = rows;
    if (!this._all && rows.length > SEARCH_ROW_CAP) {
      shown = rows.slice(0, SEARCH_ROW_CAP);
      shown.push('<div class="sd-row sd-all" data-sd="all" role="button" ' +
                 'tabindex="0">show all ' + rows.length + "</div>");
    }
    this._el.innerHTML = shown.join("");
    this._el.hidden = false;
  }
}
