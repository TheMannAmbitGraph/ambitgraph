/* The OMNISCIENT NEXT filter module. Architecture constraint: one view,
   one class, prefixed CSS, and only the public surface of each view is
   touched. */
/* FilterPanel — the filter UI, as its own module. Its single
   responsibility: how filter controls are drawn and gathered. It never
   filters anything itself — it hands a plain filter object to the ACTIVE
   view through that view's public setFilter(), and asks the view for its
   live match count via _filterStats().

   PUBLIC SURFACE:
     new FilterPanel(btnEl, hostEl, {context, targets})
        hostEl     -> the VIEW COLUMN: the panel mounts as its first
                      child, IN FLOW — opening fills the content area
                      rail-to-edge and pushes the view down. Only the
                      Filter button and Apply
                      close it; no outside-click close, so working the
                      view never snaps the layout.
        context()  -> 'whole' | 'graph'   (who is on screen)
        targets    -> {whole: WholeMap, graph: SingleGraph}
     .close()
     .refresh()   re-reads the open panel's match count from the view, for
                  a view whose own change (a new Graph mode or a new seed)
                  changes what it counts */
"use strict";

class FilterPanel {
  constructor(btn, host, opts) {
    this._btn = btn; this._opts = opts;
    this._panel = makeElement("div", "fp-panel");
    host.prepend(this._panel);
    btn.onclick = () => this._panel.classList.contains("fp-open")
      ? this.close() : this._open();
  }
  close() {
    this._panel.classList.remove("fp-open");
    this._btn.classList.remove("fp-active");
  }
  /* The open panel's count, asked of the view again: the panel refreshes it
     on its own controls, and a caller refreshes it when the view changed
     what it counts. A closed panel is left as it is; opening re-counts. */
  refresh() {
    if (this._panel.classList.contains("fp-open")) this._refreshCount();
  }

  _open() {
    const ctx = this._opts.context();
    this._panel.innerHTML = "";
    if (ctx === "graph") this._buildGraph(); else this._buildWhole();
    this._panel.classList.add("fp-open");
    this._btn.classList.add("fp-active");
    this._refreshCount();
  }

  _seg(title, options, current, onPick) {
    const sec = makeElement("div", "fp-sec");
    sec.innerHTML = "<div class='fp-h'>" + title + "</div>";
    const seg = makeElement("div", "fp-seg");
    options.forEach(([val, label]) => {
      const s = document.createElement("span");
      s.textContent = label;
      if (val === current) s.classList.add("fp-on");
      s.onclick = () => {
        seg.querySelectorAll("span").forEach(x => x.classList.remove("fp-on"));
        s.classList.add("fp-on"); onPick(val); this._refreshCount();
      };
      seg.appendChild(s);
    });
    sec.appendChild(seg); this._panel.appendChild(sec); return sec;
  }
  _checks(title, items) {   // items: [key,label,checked,onToggle]
    const sec = makeElement("div", "fp-sec");
    sec.innerHTML = "<div class='fp-h'>" + title + "</div>";
    items.forEach(([label, checked, onToggle]) => {
      const l = makeElement("label", "fp-check");
      const c = document.createElement("input"); c.type = "checkbox"; c.checked = checked;
      c.onchange = () => { onToggle(c.checked); this._refreshCount(); };
      l.appendChild(c); appendText(l, label);
      sec.appendChild(l);
    });
    this._panel.appendChild(sec); return sec;
  }
  _foot(resetFn) {
    const f = makeElement("div", "fp-foot");
    this._count = makeElement("span", "fp-count");
    f.appendChild(this._count);
    const r = makeElement("span", "sh-btn");
    r.textContent = "Reset";
    r.onclick = () => { resetFn(); this._open(); };
    const a = makeElement("span", "sh-btn primary");
    a.textContent = "Apply"; a.onclick = () => this.close();
    f.appendChild(r); f.appendChild(a);
    this._panel.appendChild(f);
  }
  _refreshCount() {
    const ctx = this._opts.context(), t = this._opts.targets[ctx];
    if (!this._count || !t || !t._filterStats) return;
    const s = t._filterStats();
    // escaped although this panel's own state writes them: the fragile shape
    // here was "these are internal values", which is a fact about today's
    // callers and not about the sink. The noun agrees with the total ("1 of
    // 1 file") and the verb with the count that matches ("1 of 3 files
    // matches", "2 of 3 files match")
    this._count.innerHTML = "<b>" + escMarkup(s.match) + "</b> of "
      + countNoun(s.total, escMarkup(s.one), escMarkup(s.label))
      + countWord(s.match, " matches", " match");
  }

  _buildWhole() {
    const wm = this._opts.targets.whole, f = wm.getFilter();
    this._seg("Minimum links", [[1,"×1"],[3,"×3"],[8,"×8"]], f.minDeg,
      v => wm.setFilter({minDeg:v}));
    this._seg("Orphans", [["show","Show"],["dim","Dim"],["hide","Hide"]], f.orphan,
      v => wm.setFilter({orphan:v}));
    this._checks("Edge kind", [
      ["include · compile-time", f.inc, v => wm.setFilter({inc:v})],
      ["calls · ×N sites", f.call, v => wm.setFilter({call:v})],
    ]);
    this._foot(() => wm.setFilter({minDeg:1, orphan:"show", inc:true, call:true}));
  }

  _buildGraph() {
    const sg = this._opts.targets.graph, f = sg.filter;
    this._seg("Direction", [["in","Inbound"],["out","Outbound"],["both","Both"]],
      f.dir, v => sg.setFilter({dir:v}));
    this._seg("Minimum call sites", [[1,"×1"],[3,"×3"],[8,"×8"]], f.minW,
      v => sg.setFilter({minW:v}));
    this._checks("Edge kind", [
      ["include · compile-time", f.inc, v => sg.setFilter({inc:v})],
      ["calls · ×N sites", f.call, v => sg.setFilter({call:v})],
    ]);
    // file kind = the repo's own folders, computed never assumed
    const sec = makeElement("div", "fp-sec");
    sec.innerHTML = "<div class='fp-h'>File kind · folder</div>";
    const chips = makeElement("div", "fp-chips");
    sg.data.folders.slice(0, 8).forEach(([name]) => {
      const c = makeElement("span", "fp-chip");
      c.textContent = name;
      const active = () => !sg.filter.folders || sg.filter.folders.has(name);
      if (active()) c.classList.add("fp-on");
      c.onclick = () => {
        let s = sg.filter.folders;
        if (!s) { s = new Set(sg.data.folders.map(x => x[0])); }
        if (s.has(name)) s.delete(name); else s.add(name);
        // full set = no filter
        sg.setFilter({folders: s.size === sg.data.folders.length ? null : s});
        c.classList.toggle("fp-on"); this._refreshCount();
      };
      chips.appendChild(c);
    });
    sec.appendChild(chips); this._panel.appendChild(sec);
    this._foot(() => sg.setFilter({dir:"both", inc:true, call:true, minW:1, folders:null}));
  }
}
