"""The embed's wiring — the shell script for the views embedded in a host page.
Each difference from a standalone page is a seam constraint: there are no
menu-tab or theme-switch blocks (the page's top menu and two-sided switch
govern; a MutationObserver on the page's data-theme drives the canvas palette
instead); everything is wrapped in one IIFE (a fragment defines no
globals beyond the view classes it ships); the probe handle is namespaced
(window.CP_NEXT)."""

INIT_JS = r"""
(function () {
"use strict";
/* CONSTRUCT ONLY VISIBLE: this
   section is display:none until the page router shows it, and WholeMap
   computes its camera fit ONCE at construct — against a hidden pane
   that fit divides by zero size and the zoom is NaN forever (fitAll
   restores the stored fit, it does not recompute: the positions stay
   finite and the canvas sized, but the zoom chip reads NaN). So the
   ENTIRE init defers until the pane actually has a box — immediate on a
   #/urcode load, lazy until the first click otherwise, correct both ways. */
function boot() {
var data = window.AMBIT_DATA;
document.getElementById("sh-n").textContent = data.nodes.length;
document.getElementById("sh-e").textContent = data.edges.length;
document.getElementById("sh-o").textContent =
  data.nodes.filter(function (n) { return n.d === 0; }).length;

var panes = {
  whole: document.getElementById("pane-whole"),
  graph: document.getElementById("pane-graph"),
  design: document.getElementById("pane-design"),
  library: document.getElementById("pane-library"),
};
var wm = new WholeMap(panes.whole, data);
var sg = new SingleGraph(panes.graph, data);
var cd = new ClassDiagram(panes.design, data);
var lb = new LibraryView(panes.library, data);

var state = { active: "whole" };
function switchView(key) {
  state.active = key;
  for (var k in panes) { panes[k].hidden = (k !== key); }
  rail.setActive(key);
  fp.close();
  document.getElementById("sh-q").placeholder =
    key === "graph" ? "Find a file — the Graph re-seeds there"
                    : "Find a file — the map flies to it";
}

/* nested quick-nav: entry points under Graph, categories under Library —
   both branches ship, one expanded (open:true) and one collapsed, so the
   rail demonstrates both states by default */
var hubs = data.nodes.map(function (n, i) { return [i, n]; })
  .filter(function (p) { return p[1].d > 0; })
  .sort(function (a, b) { return b[1].d - a[1].d; }).slice(0, 6);
var rail = new SideRail(document.getElementById("sh-rail"), {
  items: [
    { key: "whole", label: "Whole map",
      note: countNoun(data.nodes.length, "file", "files") },
    { key: "graph", label: "Graph", note: "single node", open: true,
      children: hubs.map(function (p) {
        var i = p[0], n = p[1];
        return { label: n.label, note: countNoun(n.d, "link", "links"),
                 color: wm.folderColors[n.f],
                 onClick: function () { sg.setSeed(i); switchView("graph"); }
        }; }) },
    /* the codebase drawn as its classes; the note is how many the index lists */
    { key: "design", label: "Design", note: String(cd.count()) },
    { key: "library", label: "Library", note: data.nodes.length,
      open: false,
      children: lb.categories().map(function (c) {
        return { label: c.label, note: String(c.count), color: c.color,
                 onClick: function () {
                   lb.openCategory(c.key); switchView("library"); }
        }; }) },
  ],
  active: "whole",
  onSwitch: function (k) {
    if (k === "library") { lb.home(); }
    /* the Design entry opens on its index, as Library opens on its home */
    if (k === "design") { cd.home(); }
    switchView(k);
  },
});
rail.setStatus("scan " + data.run.slice(13, 17).replace(/(..)(..)/, "$1:$2")
  + " · " + data.repo + " · read-only · " + data.engine);

var fp = new FilterPanel(
  document.getElementById("sh-filter"),
  document.querySelector(".cp-next-shell .sh-view"),
  { context: function () {
      return state.active === "graph" ? "graph" : "whole"; },
    targets: { whole: wm, graph: sg } });

/* the cross-module wires — one event each, public surfaces only */
var openGraph = function (id) {
  var i = -1;
  data.nodes.some(function (n, j) {
    if (n.id === id) { i = j; return true; } return false; });
  if (i >= 0) { sg.setSeed(i); switchView("graph"); }
};
wm.onFileOpen = openGraph;
/* the focus card's other door: the file's own page in the Library */
wm.onFileLibrary = function (id) { lb.openFile(id); switchView("library"); };
lb.onOpenGraph = openGraph;
/* the Graph's file cards get the same second door the whole map's card has */
sg.onOpenLibrary = function (id) { lb.openFile(id); switchView("library"); };
sg.onOpenWhole = function (id) { switchView("whole"); wm.flyToFile(id); };
/* a new Graph mode counts its neighbours another way and a new seed has
   other neighbours, so after either the open Filter panel counts again */
sg.onListChange = function () { fp.refresh(); };
/* a diagram's file link opens that file's page; a file page's object entry
   opens its class's diagram, found by the identity the entry hands over */
cd.onOpenLibrary = function (id) { lb.openFile(id); switchView("library"); };
lb.onOpenDesign = function (id, line, name) {
  if (cd.openClass(id, line, name)) { switchView("design"); } };

/* the dropdown searches files AND every symbol the scan named; every
   row resolves to its defining file on the whole map */
var sd = new SearchDrop(document.getElementById("sh-q"),
                        document.querySelector(".cp-next-shell .sh-search"),
                        data);
sd.onPick = function (id) { switchView("whole"); wm.flyToFile(id); };

function shellSearch() {
  var q = document.getElementById("sh-q").value;
  if (state.active === "graph") { sg.seedByQuery(q); sd.close(); return; }
  var hit = sd.first(q);
  sd.close();
  if (hit) { switchView("whole"); wm.flyToFile(hit); }
}
document.getElementById("sh-go").onclick = shellSearch;
document.getElementById("sh-q").addEventListener("keydown",
  keyHandler(ENTER_KEYS, function () { shellSearch(); }));

/* the PAGE's two-sided switch governs the theme; the canvas palette
   follows it through the attribute, never a second control */
function follow() {
  wm.setTheme(document.documentElement.dataset.theme === "light"
              ? "light" : "dark");
}
new MutationObserver(follow).observe(document.documentElement,
  { attributes: true, attributeFilter: ["data-theme"] });
follow();

window.CP_NEXT = { wm: wm, sg: sg, cd: cd, lb: lb, switchView: switchView };
}

(function waitForBox() {
  var pane = document.getElementById("pane-whole");
  if (pane && pane.offsetWidth > 0) { boot(); return; }
  requestAnimationFrame(waitForBox);
}());
}());
"""
