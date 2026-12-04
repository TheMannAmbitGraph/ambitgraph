/* The OMNISCIENT NEXT single-node view module. Architecture constraints:
   one view, one class, prefixed CSS, public surface only. */
/* SingleGraph — the single-node view, as its own module.

   THE ONE SECRET IT HIDES: how one file's neighbourhood is
   grouped, laid out and drawn — lanes, the fan, trunk weights.

   PUBLIC SURFACE (the whole contract):
     new SingleGraph(containerEl, data)
     .setSeed(fileId)         -> bool
     .seedByQuery(query)      -> bool   (prefers the most-connected match)
     .setMode('lanes'|'fan'|'orbit'|'radial'|'table'|'ledger')
     .destroy()
     .onListChange = (mode) => {}   after every setMode and every setSeed,
                                    so a control that counts what the Graph
                                    lists can count again

   Scope: LANES = inbound
   folder-lanes left, seed centre, outbound right, trunk width =
   call sites / import count. FAN = the sectored fan — inbound
   columns above, trunks converging on the seed. Two-tone
   convention: a trunk wears the FAR end's folder colour, so at
   the seed you read what kinds touch it. Edge KIND lives in the
   entry's own words ("calls ×10 sites"), never in colour. */
"use strict";

// ONE WIDTH MODEL for this view, and everything that needs to know how much
// room a string takes reads it: the per-character advance of the wider of the
// two faces the view draws with. `mono` picks that face, so the estimate errs
// toward shortening rather than overflowing.
// Declared over three lines, closing at column 0, because that is the shape
// the suite's own extractor slices a function by: a one-line declaration
// cannot be lifted out and run on its own, which is what puts this helper's
// behaviour under test without a browser.
function charAdvance(fontPx, mono){
  return fontPx * (mono ? 0.60 : 0.52);
}

// How wide a string will draw, in user units -- for budgeting a label
// against a label already placed beside it, never against a constant.
function textW(str, fontPx, mono){
  return str.length * charAdvance(fontPx, mono);
}

// The breathing room a label keeps from the drawing's edge, for the views
// that place labels on open canvas instead of inside a card.
const LABEL_MARGIN = 12;

// The seed's own Library door. Every neighbour on the pane carries one keyed
// to its own index; the seeded file needs one keyed to this.seed, or the file
// a view is ABOUT is the only file a reader cannot open from where they
// stand. Two idioms, because the views draw the seed two ways:
//   a card view (lanes, fan) draws this label inside the card, end-anchored,
//   and the name's room shrinks by the width measured below so the two share
//   one budget instead of being drawn beside each other and hoped;
//   a starburst view (orbit, radial) puts the door on the seed's own centred
//   NAME, exactly as every neighbour name is a door, because a third centred
//   line would land on the inner ring.
const SEED_DOOR = "library ↗", SEED_DOOR_GAP = 8;

// The seed's door to the folder the file actually lives in, drawn as the
// mark a reader already reads as "a folder". The Library's heading carries
// the same door; a reader standing on the graph is looking at the same
// file and should not have to cross to the other pane to reach it.
const SEED_FOLDER = "📁", SEED_FOLDER_ROOM = 18;

/* The seed card's folder mark: the glyph, which COPIES the path to the
   folder this file lives in, or nothing at all when the run recorded no
   root. The path itself is asked of the shared module, never rebuilt here.

   It copies rather than opens because the page cannot open a local folder
   where it serves: a browser refuses a file: navigation from an http
   origin. An anchor here would be worse than useless -- on the served page
   it does nothing at all, and its target="_blank" form opens an error tab
   on the exported one. The title says copy, because that is what happens. */
function seedFolderMark(root, uid, x, y, anchor){
  const where = fileFolder(root, uid);
  if (!where) return "";
  /* the folder path lands inside a double-quoted attribute below, so it goes
     through the one shared escaper rather than a chain written out here: a
     hand-written chain of three characters misses `>` and the single quote */
  const safe = escMarkup(where.path);
  return '<text x="' + x + '" y="' + y + '" ' +
    (anchor ? 'text-anchor="' + anchor + '" ' : "") +
    'font-size="11" style="cursor:pointer" data-copy="' + safe + '">' +
    '<title>copy the path to the folder this file lives in</title>' +
    SEED_FOLDER + "</text>";
}

// The starburst views' door back to the Whole map: a centred line at (x, y),
// under the seed's own name. The pane's click handler finds it by its
// data-open-whole attribute and flies the Whole map to the seed.
function wholeMapDoor(x, y){
  return '<text ' + markupAttrs({x: x, y: y, "text-anchor": "middle", "font-size": 10,
    fill: "var(--accent)", "data-open-whole": 1, style: "cursor:pointer"}) +
    '>↗ see on the Whole map</text>';
}

// What the door costs a name sharing its row, at the size the cards draw it.
function seedDoorRoom(cardRoom){
  return cardRoom - textW(SEED_DOOR, 10, false) - SEED_DOOR_GAP;
}

// The room a card gives a label, in characters. An SVG <text> has no idea
// which <rect> it was drawn beside, so nothing stops a long label crossing
// the card's edge -- every label inside a box goes through here instead, and
// comes back short enough to sit inside it. This bounds a label's LENGTH
// through the estimate above; what a reader actually sees is measured in
// pixels by the rendered pins, because an average advance cannot promise a
// width for the proportional face.
function fit(str, maxPx, fontPx, mono){
  const room = Math.max(3, Math.floor(maxPx / charAdvance(fontPx, mono)));
  return str.length <= room ? str : str.slice(0, room - 1) + "\u2026";
}

/* Break a text into rows no wider than `w`, cutting nothing.
 * Logic: fills rows greedily at the text's spaces; a word wider than a
 *   whole row is broken into row-wide pieces, so every character is drawn.
 *   The companion of fit() for a label that must be shown whole: fit()
 *   shortens a label to one row, this spreads it over as many as it needs.
 * @param text: the text to wrap (string)
 * @param w: the widest a row may draw (number)
 * @param size: the font size the width is estimated at (number)
 * @return: the rows (array of string)
 */
function wrapRows(text, w, size){
  const rows = [];
  text.split(" ").forEach(word => {
    const last = rows.length ? rows[rows.length - 1] : null;
    if (last !== null && textW(last + " " + word, size, true) <= w) {
      rows[rows.length - 1] = last + " " + word;
    } else rows.push(...wordPieces(word, w, size));
  });
  return rows;
}

/* One word as consecutive pieces no wider than `w`, so it can span rows
 * whole; a word that fits is its own one piece.
 * @param word: the word to break (string)
 * @param w: the widest a piece may draw (number)
 * @param size: the font size the width is estimated at (number)
 * @return: the pieces, in order (array of string)
 */
function wordPieces(word, w, size){
  if (textW(word, size, true) <= w) return [word];
  // how many characters a row holds, at least one so every piece advances
  const room = Math.max(1, Math.floor(w / charAdvance(size, true)));
  const out = [];
  for (let at = 0; at < word.length; at += room) out.push(word.slice(at, at + room));
  return out;
}

class SingleGraph {
  constructor(container, data) {
    this.container = container;
    this.data = data;
    this.mode = "lanes";
    this.seed = -1;
    this.onOpenWhole = null;
    this.onListChange = null;
    this.filter = {dir:"both", inc:true, call:true, minW:1, folders:null};

    const PAL = ["#6ea8ff","#ff7d9e","#8b96a8","#a78bfa","#45d6c2","#66d17a",
                 "#f0a05a","#7fd4e8","#c9a2ff","#e8748f","#9fb6c9"];
    this.folderColor = {};
    data.folders.forEach((f,i)=>this.folderColor[f[0]] = PAL[i % PAL.length]);

    // inbound rank, computed once: 1 + how many nodes have more inbound
    const sorted = data.nodes.map(n=>n.in).sort((a,b)=>b-a);
    this.rankOf = v => 1 + sorted.findIndex(x=>x<=v);

    // the head holds the seed's title and the drawing switch; the scrolling
    // canvas the drawings land in follows it
    const head =
      '<div class="sg-head">' +
      '  <div class="sg-title">Graph <span class="sg-seed">— no seed yet</span></div>' +
      '  <div class="sg-modes">' +
      '    <span class="sg-mode sg-on" data-m="lanes" role="button" tabindex="0">Lanes</span>' +
      '    <span class="sg-mode" data-m="fan" role="button" tabindex="0">Fan</span>' +
      '    <span class="sg-mode" data-m="orbit" role="button" tabindex="0">Orbit</span>' +
      '    <span class="sg-mode" data-m="radial" role="button" tabindex="0">Radial</span>' +
      '    <span class="sg-mode" data-m="table" role="button" tabindex="0">Table</span>' +
      '    <span class="sg-mode" data-m="ledger" role="button" tabindex="0">Ledger</span>' +
      '    <span class="sg-mode" data-fit="1" role="button" tabindex="0" title="fit">⊙</span>' +
      '  </div>' +
      '</div>';
    container.innerHTML = head + '<div class="sg-scroll"><div class="sg-canvas"></div></div>';
    this._title = container.querySelector(".sg-seed");
    this._canvas = container.querySelector(".sg-canvas");
    container.querySelectorAll(".sg-mode[data-m]").forEach(el=>{
      const go = ()=>this.setMode(el.dataset.m);
      el.onclick = go;
      el.addEventListener("keydown", keyHandler(ENTER_KEYS, go));
    });
    container.querySelector("[data-fit]").onclick = ()=>this._fitView();
    this._expanded = new Set();      // lanes the user opened ("+N more")
    this._outExpanded = false; this._restExpanded = false;
    // click-to-reseed / expand / the reverse door — suppressed after a drag-pan
    this._canvas.addEventListener("click", e => {
      if (this._panMoved) { this._panMoved = false; return; }
      const w = e.target.closest("[data-open-whole]");
      if (w) { if (typeof this.onOpenWhole === "function" && this.seed >= 0)
                 this.onOpenWhole(this.data.nodes[this.seed].id); return; }
      const ex = e.target.closest("[data-expand]");
      if (ex) { const f = ex.getAttribute("data-expand");
        this._expanded.has(f) ? this._expanded.delete(f) : this._expanded.add(f);
        this._render(); return; }
      const eo = e.target.closest("[data-expand-out]");
      if (eo) { this._outExpanded = !this._outExpanded; this._render(); return; }
      const er = e.target.closest("[data-expand-rest]");
      if (er) { this._restExpanded = !this._restExpanded; this._render(); return; }
      // the folder mark hands over a path; it is read before the Library
      // door because a mark drawn inside a card must not re-aim the graph
      const mark = e.target.closest("[data-copy]");
      if (mark) { copyPath(mark.getAttribute("data-copy"), mark); return; }
      const lib = e.target.closest("[data-lib]");
      if (lib) { const n = this.data.nodes[Number(lib.getAttribute("data-lib"))];
        if (n && this.onOpenLibrary) this.onOpenLibrary(n.id);
        return; }
      const t = e.target.closest("[data-seed]");
      if (t) this.setSeed(Number(t.getAttribute("data-seed")));
    });
    /* a door the canvas draws as a focusable button (a Ledger or Table row's
       Library and re-seed doors, an entry card) answers Enter and Space as a
       native button does: the key becomes a click on that door, so the one
       click handler above decides what it opens. A key press is never the end
       of a drag, so the drag guard is cleared first. */
    this._canvas.addEventListener("keydown", keyHandler(PRESS_KEYS, e => {
      // the focused door the key landed on, if it is one this canvas drew
      const door = e.target.closest ? e.target.closest('[role="button"]') : null;
      if (!door || !this._canvas.contains(door)) return;
      e.preventDefault();
      this._panMoved = false;
      door.click();
    }));
    /* zoom in and out in different areas: wheel zooms the
       diagram about the cursor, drag pans it — viewBox arithmetic, no
       physics, the graph STATES while the map FEELS */
    this._vb = null; this._vbBase = null; this._panMoved = false;
    this._canvas.addEventListener("wheel", e => {
      const svg = this._canvas.querySelector("svg"); if (!svg) return;
      e.preventDefault();
      const r = svg.getBoundingClientRect(), vb = this._vb;
      const mx = vb.x + (e.clientX - r.left) / r.width * vb.w;
      const my = vb.y + (e.clientY - r.top) / r.height * vb.h;
      const k = e.deltaY < 0 ? 1/1.2 : 1.2;
      const nw = Math.min(this._vbBase.w, Math.max(this._vbBase.w/10, vb.w*k));
      const nh = nw * (this._vbBase.h/this._vbBase.w);
      this._vb = { x: mx-(mx-vb.x)*(nw/vb.w), y: my-(my-vb.y)*(nh/vb.h), w:nw, h:nh };
      this._applyVB();
    }, {passive:false});
    let pd = null;
    this._canvas.addEventListener("mousedown", e => {
      const svg = this._canvas.querySelector("svg"); if (!svg) return;
      pd = {x:e.clientX, y:e.clientY}; });
    addEventListener("mousemove", e => {
      if (!pd) return;
      const svg = this._canvas.querySelector("svg"); if (!svg) return;
      const r = svg.getBoundingClientRect(), vb = this._vb;
      const dx = (e.clientX-pd.x)/r.width*vb.w, dy = (e.clientY-pd.y)/r.height*vb.h;
      if (Math.abs(e.clientX-pd.x)+Math.abs(e.clientY-pd.y) > 4) this._panMoved = true;
      this._vb = {x:vb.x-dx, y:vb.y-dy, w:vb.w, h:vb.h};
      pd = {x:e.clientX, y:e.clientY};
      this._applyVB(); });
    addEventListener("mouseup", () => { pd = null; });
    this._renderEmpty();
  }

  _applyVB(){ const svg = this._canvas.querySelector("svg");
    if (svg && this._vb) svg.setAttribute("viewBox",
      this._vb.x+" "+this._vb.y+" "+this._vb.w+" "+this._vb.h); }
  _fitView(){ if (this._vbBase){ this._vb = {...this._vbBase}; this._applyVB(); } }

  seedByQuery(q){
    q=(q||"").trim().toLowerCase(); if(!q) return false;
    let hit=-1,bd=-1;
    this.data.nodes.forEach((n,i)=>{
      if(n.id.toLowerCase().includes(q)&&n.d>bd){bd=n.d;hit=i;} });
    if(hit<0) return false;
    return this.setSeed(hit);
  }

  setMode(m){
    this.mode = ["fan","orbit","radial","table","ledger"].includes(m) ? m : "lanes";
    this.container.querySelectorAll(".sg-mode").forEach(el=>
      el.classList.toggle("sg-on", el.dataset.m===this.mode));
    if(this.seed>=0) this._render();
    this._listChanged();
  }

  /* Tell whoever counts what the Graph lists that the list changed: the
     Filter's match count depends on the mode and on the seed, so a new mode
     or a new seed must be counted again. */
  _listChanged(){
    if(typeof this.onListChange==="function") this.onListChange(this.mode);
  }

  setSeed(i){
    if(i==null||i<0||i>=this.data.nodes.length) return false;
    if(i!==this.seed){ this._expanded.clear();
      this._outExpanded=false; this._restExpanded=false; }
    this.seed=i;
    this._title.innerHTML = "— <span class='sg-file'>" +
      escMarkup(this.data.nodes[i].id) + "</span>" +
      " <span class='sg-dim'>· the seed and everything one hop away · click any file to re-seed</span>";
    this._render();
    this._listChanged();
    return true;
  }

  destroy(){ this.container.innerHTML=""; }

  /* ---------------- internals ---------------- */

  _neigh(applyFilter=true){
    // inbound/outbound entries, deduped per file, weights summed. Beside the
    // summed weight each entry keeps its call sites and whether an include
    // links it, apart: an include weighs 1, so the weight alone mixes the two
    const i=this.seed, N=this.data.nodes, F=this.filter;
    const IN=new Map(), OUT=new Map();
    // the far files of the unproven includes the Filter shows, each way
    const unprovenIn=new Set(), unprovenOut=new Set();
    // fold one proven edge into its file's entry
    const fold=(r,e)=>{ r.w+=e.w; r.call=r.call||e.k==="call";
      if(e.k==="call") r.sites+=e.w; else r.inc=true; };
    // whether the Filter shows an include matched by name but not proven, that
    // runs the way `hidden` is not and reaches the file `far`: includes checked,
    // no minimum of call sites (an include has none), and the far file's folder chosen
    const unprovenShown=(hidden,far)=>!applyFilter ||
      (F.inc && F.dir!==hidden && F.minW<=1 && (!F.folders||F.folders.has(N[far].f)));
    this.data.edges.forEach(e=>{
      if(e.k==="unp"){
        if(e.t===i && unprovenShown("out", e.s)) unprovenIn.add(e.s);
        if(e.s===i && unprovenShown("in", e.t)) unprovenOut.add(e.t);
        return; }
      if(applyFilter){
        if(e.k==="call"&&!F.call)return;
        if(e.k==="inc"&&!F.inc)return;
      }
      if(e.t===i && (!applyFilter||F.dir!=="out")){
        if(applyFilter&&F.folders&&!F.folders.has(N[e.s].f))return;
        const r=IN.get(e.s)||{j:e.s,w:0,call:false,sites:0,inc:false};
        fold(r,e); IN.set(e.s,r); }
      if(e.s===i && (!applyFilter||F.dir!=="in")){
        if(applyFilter&&F.folders&&!F.folders.has(N[e.t].f))return;
        const r=OUT.get(e.t)||{j:e.t,w:0,call:false,sites:0,inc:false};
        fold(r,e); OUT.set(e.t,r); }
    });
    // "Minimum call sites" compares each direction's call sites, never the
    // summed weight, in which an include counts as one more site. The entries
    // it drops are kept apart, so a view that lists each file once can still
    // name a direction the minimum hides
    const belowIn=new Map(), belowOut=new Map();
    // move each entry under the minimum out of its direction and into the kept-apart map
    const drop=(from,into)=>[...from.keys()].forEach(k=>{
      if(from.get(k).sites<F.minW){ into.set(k, from.get(k)); from.delete(k); } });
    if(applyFilter&&F.minW>1){ drop(IN, belowIn); drop(OUT, belowOut); }
    // an unproven include is counted once per far file, and never for a file
    // a view already lists as a proven neighbour, whichever way it is linked
    const unlisted=far=>[...far].filter(j=>!IN.has(j) && !OUT.has(j)).length;
    const unprovenTargets=unlisted(unprovenOut), unprovenImporters=unlisted(unprovenIn);
    const lanes=new Map();
    IN.forEach(r=>{ const f=N[r.j].f;
      const L=lanes.get(f)||{f:f,files:[],total:0};
      L.files.push(r); L.total+=r.w; lanes.set(f,L); });
    const laneArr=[...lanes.values()].sort((a,b)=>b.files.length-a.files.length);
    laneArr.forEach(L=>L.files.sort((a,b)=>b.w-a.w));
    return {IN, OUT:[...OUT.values()].sort((a,b)=>b.w-a.w),
            lanes:laneArr, unprovenTargets, unprovenImporters, belowIn, belowOut};
  }

  setFilter(f){
    Object.assign(this.filter, f);
    if(this.seed>=0) this._render();
  }
  /* The Filter panel's "N of M neighbours match", counted the way the drawn
     mode lists them: the Ledger lists each file once however many directions
     link it, so in that mode both numbers count distinct files; every other
     mode counts one entry per direction, as its rows and cards do. The noun
     comes in both numbers, `one` for a total of one and `label` for every
     other total.
     @return: {match, total, one, label} (object) */
  _filterStats(){
    if(this.seed<0) return {match:0, total:0, one:"neighbour", label:"neighbours"};
    const all=this._neigh(false), cur=this._neigh(true);
    // the files a neighbourhood links, each once whichever direction links it
    const files=g=>new Set([...g.IN.keys(), ...g.OUT.map(r=>r.j)]).size;
    const count=g=>this.mode==="ledger" ? files(g) : g.IN.size+g.OUT.length;
    return {match:count(cur), total:count(all), one:"neighbour", label:"neighbours"};
  }

  /* an empty Graph offers ENTRY POINTS, never a blank pane */
  _renderEmpty(){
    const N=this.data.nodes, FC=this.folderColor, esc=escMarkup;
    const top=[...N.keys()].filter(i=>N[i].d>0)
      .sort((a,b)=>N[b].d-N[a].d).slice(0,12);
    let h='<div class="sg-entries">'+
      '<div class="sg-eh">Entry points — the most connected files in this repo · '+
      'click one to seed the graph, or double-click any dot on the Whole map</div>'+
      '<div class="sg-egrid">';
    top.forEach(i=>{ const n=N[i];
      h+='<div class="sg-entry" data-seed="'+i+'" role="button" tabindex="0">'+
         '<div class="sg-e-name"><span class="sg-e-dot" style="background:'+
           (FC[n.f]||"#8b96a8")+'"></span>'+esc(n.label)+'</div>'+
         '<div class="sg-e-path">'+esc(n.id)+'</div>'+
         /* n.f is the scanned FOLDER name, escaped like its neighbours
            n.label and n.id */
         /* the counts are escaped like the names beside them: a field the
            artifact declares a count carries whatever its producer wrote */
         '<div class="sg-e-meta">'+countNoun(n.d, 'link', 'links')+' · '+esc(n.in)+' inbound · '+esc(n.f)+'/</div></div>'; });
    h+='</div></div>';
    this._canvas.innerHTML=h;
  }

  _render(){
    const g=this._neigh();
    this._canvas.innerHTML =
      this.mode==="fan"    ? this._fanSVG(g)    :
      this.mode==="orbit"  ? this._orbitSVG(g)  :
      this.mode==="radial" ? this._radialSVG(g) :
      this.mode==="table"  ? this._tableHTML(g) :
      this.mode==="ledger" ? this._ledgerHTML(g) : this._lanesSVG(g);
    const svg=this._canvas.querySelector("svg");
    if(svg){ const vb=svg.getAttribute("viewBox").split(" ").map(Number);
      this._vbBase={x:vb[0],y:vb[1],w:vb[2],h:vb[3]};
      this._vb={...this._vbBase}; }
  }

  /* every drawn edge states its direction: one arrowhead marker per
     SVG, oriented by the path it rides, wearing that edge's own
     stroke colour; every edge is emitted source-to-target of the
     REAL edge so marker-end is the only form needed */
  _arrowDefs(){
    return '<defs><marker id="sg-ah" viewBox="0 0 8 8" refX="6.5" refY="4" '+
      'markerWidth="13" markerHeight="13" markerUnits="userSpaceOnUse" orient="auto">'+
      '<path d="M0,0 L8,4 L0,8 z" fill="context-stroke" stroke="var(--void)" stroke-width="1"/></marker></defs>';
  }

  /* ---- LANES: lanes left, seed centre, reaches right ---- */
  _lanesSVG(g){
    const N=this.data.nodes, seed=N[this.seed], FC=this.folderColor;
    const esc=escMarkup;
    const SHOW_LANES=this._restExpanded?99:4, SHOW_FILES=3,
          SHOW_OUT=this._outExpanded?999:6;
    const lanes=g.lanes.slice(0,SHOW_LANES);
    const restLanes=g.lanes.slice(SHOW_LANES);
    const restCount=restLanes.reduce((s,L)=>s+L.files.length,0);

    const shown = L => this._expanded.has(L.f) ? L.files.length
                                               : Math.min(SHOW_FILES, L.files.length);
    const laneH = L => 30 + shown(L)*17 +
                       (L.files.length>SHOW_FILES?17:0) + 10;
    let y=64; const lanePos=[];
    lanes.forEach(L=>{ lanePos.push(y); y+=laneH(L)+14; });
    let restY=-1;
    if(restCount){ restY=y; y+=44; }
    const leftBottom=y;

    const outs=g.OUT.slice(0,SHOW_OUT);
    const outRest=g.OUT.length-outs.length;
    let ry=64; const outPos=[];
    outs.forEach(()=>{ outPos.push(ry); ry+=52; });
    if(outRest>0||g.unprovenTargets>0){ ry+=48; }
    const H=Math.max(leftBottom, ry+40, 420);
    const seedY=H/2-52;

    let s='<svg viewBox="0 0 1200 '+H+'" xmlns="http://www.w3.org/2000/svg" '+
          'style="width:100%;height:auto;display:block" font-family="\'DM Sans\',sans-serif">'+this._arrowDefs();
    s+='<text x="40" y="34" font-size="11" letter-spacing="1.4" fill="var(--dim)">IMPORTED BY · '+g.IN.size+' · FOLDER LANES</text>';
    s+='<text x="1160" y="34" text-anchor="end" font-size="11" letter-spacing="1.4" fill="var(--dim)">THIS FILE REACHES · '+(g.OUT.length)+'</text>';

    // trunks first (under boxes) — colour = the LANE's folder (the far end)
    lanes.forEach((L,k)=>{
      const yA=lanePos[k]+laneH(L)/2;
      const w=Math.min(14, 2+Math.log2(1+L.total)*2.2);
      s+='<path d="M 292 '+yA+' C 400 '+yA+' 420 '+(seedY+52)+' 508 '+(seedY+52)+'" '+
         'fill="none" stroke="'+FC[L.f]+'" stroke-width="'+w+'" stroke-opacity=".55" stroke-linecap="round" marker-end="url(#sg-ah)"/>';
    });
    if(restCount){ const yA=restY+22;
      s+='<path d="M 292 '+yA+' C 400 '+yA+' 420 '+(seedY+66)+' 508 '+(seedY+66)+'" '+
         'fill="none" stroke="var(--dim)" stroke-width="2.5" stroke-opacity=".45" stroke-dasharray="3 4" marker-end="url(#sg-ah)"/>'; }
    outs.forEach((r,k)=>{ const yB=outPos[k]+22; const f=N[r.j].f;
      const w=Math.min(10, 1.5+Math.log2(1+r.w)*1.8);
      s+='<path d="M 736 '+(seedY+44+k*6)+' C 800 '+(seedY+44+k*6)+' 800 '+yB+' 856 '+yB+'" '+
         'fill="none" stroke="'+FC[f]+'" stroke-width="'+w+'" stroke-opacity=".6" stroke-linecap="round" marker-end="url(#sg-ah)"/>'; });

    // lane boxes
    lanes.forEach((L,k)=>{ const yy=lanePos[k], hh=laneH(L), col=FC[L.f];
      s+='<rect x="40" y="'+yy+'" width="252" height="'+hh+'" rx="6" fill="var(--panel)" stroke="var(--line2)"/>';
      s+='<rect x="40" y="'+yy+'" width="4" height="'+hh+'" rx="2" fill="'+col+'"/>';
      s+='<text x="56" y="'+(yy+20)+'" font-size="11.5" font-weight="700" fill="'+col+'">'+esc(L.f.toUpperCase())+'</text>';
      s+='<text x="278" y="'+(yy+20)+'" text-anchor="end" font-size="11" font-weight="700" fill="var(--muted)">'+L.files.length+'</text>';
      const nShow=shown(L);
      // The name is budgeted against the door drawn beside it rather than
      // against a constant: the door's own text decides how much room is
      // left, so a longer filename cannot be made to run into it.
      const LANE_DOOR="library", LANE_DOOR_X=232, LANE_NAME_X=56, LANE_GAP=8;
      const laneNameRoom=LANE_DOOR_X - textW(LANE_DOOR, 9.5, false)
                         - LANE_GAP - LANE_NAME_X;
      L.files.slice(0,nShow).forEach((r,m)=>{ const fy=yy+38+m*17;
        s+='<text x="'+LANE_NAME_X+'" y="'+fy+'" font-family="\'JetBrains Mono\',monospace" font-size="10.5" fill="var(--ink)" data-seed="'+r.j+'" style="cursor:pointer">'+
           esc(fit(N[r.j].id.split("/").pop(), laneNameRoom, 10.5, true))+'</text>';
        s+='<text x="'+LANE_DOOR_X+'" y="'+fy+'" text-anchor="end" font-size="9.5" font-weight="700" '+
           'fill="var(--accent)" data-lib="'+r.j+'" style="cursor:pointer">'+LANE_DOOR+'</text>';
        // the number is the call sites the Filter's minimum compares; an
        // include with no call has none, so nothing is printed beside it
        if(r.call)
          s+='<text x="278" y="'+fy+'" text-anchor="end" font-family="\'JetBrains Mono\',monospace" font-size="10" fill="var(--dim)">×'+esc(r.sites)+'</text>'; });
      if(L.files.length>SHOW_FILES)
        s+='<text x="56" y="'+(yy+38+nShow*17)+'" font-size="10.5" font-weight="700" fill="'+col+'" '+
           'data-expand="'+esc(L.f)+'" style="cursor:pointer">'+
           (this._expanded.has(L.f)? '− collapse this lane'
            : '+'+(L.files.length-SHOW_FILES)+' more in this lane — open')+'</text>'; });
    if(restCount)
      s+='<rect x="40" y="'+restY+'" width="252" height="36" rx="6" fill="none" stroke="var(--line2)" stroke-dasharray="4 3" data-expand-rest="1" style="cursor:pointer"/>'+
         '<text x="56" y="'+(restY+23)+'" font-size="11" fill="var(--muted)" data-expand-rest="1" style="cursor:pointer">+'+countNoun(restLanes.length, 'other folder', 'other folders')+
         ' · '+countNoun(restCount, 'file', 'files')+' — open</text>';
    if(this._restExpanded && g.lanes.length>4)
      s+='<text x="40" y="'+(leftBottom+8)+'" font-size="11" font-weight="700" fill="var(--accent)" data-expand-rest="1" style="cursor:pointer">− collapse to the top four lanes</text>';

    // seed card
    s+='<rect x="508" y="'+seedY+'" width="228" height="118" rx="8" fill="var(--panel)" stroke="var(--gold)" stroke-width="1.5"/>';
    s+='<circle cx="526" cy="'+(seedY+22)+'" r="4" fill="var(--gold)"/>';
    s+='<text x="538" y="'+(seedY+26)+'" font-size="9.5" letter-spacing="1.2" fill="var(--dim)">SEED · '+esc(seed.f.toUpperCase())+'</text>';
    // the name gives up exactly the room the door beside it needs: 196px of
    // card inner width, less the door's measured width and its gap
    s+='<text x="524" y="'+(seedY+52)+'" font-family="\'JetBrains Mono\',monospace" font-size="15" font-weight="700" fill="var(--ink)">'+
       esc(fit(seed.id.split("/").pop(), seedDoorRoom(196), 15, true))+'</text>';
    s+='<text x="720" y="'+(seedY+52)+'" text-anchor="end" font-size="10" '+
       'font-weight="700" fill="var(--accent)" data-lib="'+this.seed+'" '+
       'style="cursor:pointer">'+SEED_DOOR+'</text>';
    // the folder row carries the door to that folder: the mark sits at the
    // row's left and the path it opens reads beside it, its room reduced by
    // exactly what the mark takes
    s+=seedFolderMark(this.data.root, seed.id, 524, seedY+70, "");
    s+='<text x="'+(524+SEED_FOLDER_ROOM)+'" y="'+(seedY+70)+'" font-size="10.5" fill="var(--muted)">'+
       esc(fit(seed.id.split("/").slice(0,-1).join("/")+"/",
               196-SEED_FOLDER_ROOM, 10.5, false))+'</text>';
    s+='<line x1="524" y1="'+(seedY+80)+'" x2="720" y2="'+(seedY+80)+'" stroke="var(--line)"/>';
    // two lines, because one never fitted: 196px of card against a sentence
    // that runs past 250 as soon as the rank or the symbol count grows
    s+='<text x="524" y="'+(seedY+95)+'" font-size="10" letter-spacing=".5" fill="var(--dim)">'+
       esc(fit(g.IN.size+' in · '+g.OUT.length+' out · #'+this.rankOf(seed.in)+' most connected',
               196, 10, false))+'</text>';
    s+='<text x="524" y="'+(seedY+108)+'" font-size="10" letter-spacing=".5" fill="var(--dim)">'+
       esc(fit(seed.sy+' '+countWord(seed.sy, 'symbol', 'symbols'), 196, 10, false))+'</text>';
    s+='<text x="524" y="'+(seedY+138)+'" font-size="11" font-weight="700" fill="var(--accent)" '+
       'data-open-whole="1" style="cursor:pointer">↗ see on the Whole map</text>';

    // outbound boxes. The two doors' own texts and anchors live here, so the
    // meta line beside them is budgeted against what is actually drawn.
    const OUT_GRAPH="graph ↗", OUT_LIB="library ↗";
    const OUT_META_X=870, OUT_GRAPH_X=1086, OUT_LIB_X=1146, OUT_GAP=8;
    outs.forEach((r,k)=>{ const yy=outPos[k], n=N[r.j], col=FC[n.f];
      s+='<rect x="856" y="'+yy+'" width="304" height="40" rx="6" fill="var(--panel)" stroke="'+col+'" stroke-opacity=".7" data-seed="'+r.j+'" style="cursor:pointer"/>';
      s+='<text x="870" y="'+(yy+18)+'" font-family="\'JetBrains Mono\',monospace" font-size="11" fill="var(--ink)" data-seed="'+r.j+'" style="cursor:pointer">'+
         esc(fit(n.id.split("/").pop(), 276, 11, true))+'</text>';
      // The meta line stops where the nearer door begins, measured from that
      // door's own text rather than from a constant, so neither can run into
      // the other however long the folder name grows.
      const metaRoom=OUT_GRAPH_X - textW(OUT_GRAPH, 9.5, false)
                     - OUT_GAP - OUT_META_X;
      s+='<text x="'+OUT_META_X+'" y="'+(yy+32)+'" font-size="9.5" fill="var(--muted)">'+
         esc(fit(n.f+' · '+(r.call? 'calls ×'+r.sites+' '+countWord(r.sites, 'site', 'sites') : 'include'),
                 metaRoom, 9.5, false))+'</text>';
      s+='<text x="'+OUT_LIB_X+'" y="'+(yy+32)+'" text-anchor="end" font-size="9.5" font-weight="700" '+
         'fill="var(--accent)" data-lib="'+r.j+'" style="cursor:pointer">'+OUT_LIB+'</text>';
      s+='<text x="'+OUT_GRAPH_X+'" y="'+(yy+32)+'" text-anchor="end" font-size="9.5" font-weight="700" '+
         'fill="'+col+'" data-seed="'+r.j+'" style="cursor:pointer">'+OUT_GRAPH+'</text>'; });
    let tailY=(outs.length? outPos[outs.length-1]+52 : 64);
    if(outRest>0)
      s+='<rect x="856" y="'+tailY+'" width="304" height="34" rx="6" fill="none" stroke="var(--line2)" stroke-dasharray="4 3" data-expand-out="1" style="cursor:pointer"/>'+
         '<text x="870" y="'+(tailY+21)+'" font-size="10.5" fill="var(--muted)" data-expand-out="1" style="cursor:pointer">+'+countNoun(outRest, 'more target', 'more targets')+' — open</text>';
    if(this._outExpanded && g.OUT.length>6)
      s+='<text x="856" y="'+(tailY+(outRest>0?52:16))+'" font-size="10.5" font-weight="700" fill="var(--accent)" data-expand-out="1" style="cursor:pointer">− collapse targets</text>';
    if(g.unprovenTargets>0){ const uy=tailY+(outRest>0?42:0);
      s+='<rect x="856" y="'+uy+'" width="304" height="34" rx="6" fill="none" stroke="var(--dim)" stroke-dasharray="3 4"/>'+
         '<text x="870" y="'+(uy+21)+'" font-size="10.5" fill="var(--dim)">+'+countNoun(g.unprovenTargets, 'unproven target', 'unproven targets')+' · matched, not proven</text>'; }

    s+='</svg>';
    return s;
  }

  /* ---- ORBIT: the seed at the centre, every one-hop neighbour on rings —
     THE STRONGER THE LINK, THE CLOSER THE RING; angle grouped into
     folder sectors so the orbit is sorted, never a starburst.
     Filled dot = points at the seed · hollow = the seed reaches it. ---- */
  _orbitSVG(g){
    const N=this.data.nodes, seed=N[this.seed], FC=this.folderColor, esc=escMarkup;
    const W=1100, H=660, cx=W/2, cy=H/2, R0=120, R1=300;
    const all=[];
    g.IN.forEach(r=>all.push({...r, out:false}));
    g.OUT.forEach(r=>all.push({...r, out:true}));
    if(!all.length) return '<div class="sg-empty">No proven edges on this seed.</div>';
    const maxW=Math.max(...all.map(r=>r.w));
    const rOf=w=> R0 + (R1-R0)*(1 - Math.log(1+w)/Math.log(1+maxW||2));
    // folder sectors, biggest first, sorted — the ORBIT is sorted
    const groups=new Map();
    all.forEach(r=>{ const f=N[r.j].f;
      (groups.get(f)||groups.set(f,[]).get(f)).push(r); });
    const gArr=[...groups.entries()].sort((a,b)=>b[1].length-a[1].length);
    gArr.forEach(([,rs])=>rs.sort((a,b)=>b.w-a.w));
    let s='<svg viewBox="0 0 '+W+' '+H+'" xmlns="http://www.w3.org/2000/svg" '+
      'style="width:100%;height:auto;display:block" font-family="\'DM Sans\',sans-serif">'+this._arrowDefs();
    // ring guides
    [R0,(R0+R1)/2,R1].forEach(r=>{
      s+='<circle cx="'+cx+'" cy="'+cy+'" r="'+r+'" fill="none" stroke="var(--line)" stroke-dasharray="3 6"/>'; });
    s+='<text x="'+(cx+R0+4)+'" y="'+(cy-6)+'" font-size="9" fill="var(--dim)">strong</text>';
    s+='<text x="'+(cx+R1+4)+'" y="'+(cy-6)+'" font-size="9" fill="var(--dim)">weak</text>';
    // sectors
    const total=all.length; let a0=-Math.PI/2;
    gArr.forEach(([f,rs])=>{
      const span=Math.max(rs.length/total*Math.PI*2, 0.28);
      const col=FC[f]||"#8b96a8";
      // sector label at the rim
      const mid=a0+span/2, lx=cx+Math.cos(mid)*(R1+34), ly=cy+Math.sin(mid)*(R1+34);
      s+='<text x="'+lx+'" y="'+ly+'" text-anchor="middle" font-size="11.5" font-weight="700" fill="'+col+'">'+
         esc(f)+' · '+rs.length+'</text>';
      rs.forEach((r,k)=>{
        const a=a0 + span*(k+0.5)/rs.length;
        const rr=rOf(r.w);
        const x=cx+Math.cos(a)*rr, y=cy+Math.sin(a)*rr;
        const wdt=Math.min(3, 0.6+Math.log(1+r.w)*0.8);
        // the drawn line runs source-to-target of the real edge, so the
        // arrowhead is always marker-end; inbound heads stop at the seed
        // disc's rim instead of vanishing under it
        const dl=Math.max(1,Math.hypot(x-cx,y-cy)), sx=cx+(x-cx)/dl*22, sy=cy+(y-cy)/dl*22;
        s+= r.out
          ? '<line x1="'+cx+'" y1="'+cy+'" x2="'+x+'" y2="'+y+'" stroke="'+col+'" stroke-width="'+wdt+'" stroke-opacity=".38" marker-end="url(#sg-ah)"/>'
          : '<line x1="'+x+'" y1="'+y+'" x2="'+sx+'" y2="'+sy+'" stroke="'+col+'" stroke-width="'+wdt+'" stroke-opacity=".38" marker-end="url(#sg-ah)"/>';
        const nr=3+Math.min(4,Math.log(1+r.w)*1.6);
        s+= r.out
          ? '<circle cx="'+x+'" cy="'+y+'" r="'+nr+'" fill="var(--void)" stroke="'+col+'" stroke-width="2" data-seed="'+r.j+'" style="cursor:pointer"/>'
          : '<circle cx="'+x+'" cy="'+y+'" r="'+nr+'" fill="'+col+'" data-seed="'+r.j+'" style="cursor:pointer"/>';
        if(k<2||r.w>=Math.max(3,maxW*0.5)){
          const rightward=Math.cos(a)>=0;
          const tx=x+(rightward?8:-8);
          // No card holds these labels, so the drawing's own edge is the
          // boundary: a label is budgeted to the margin on the side it grows
          // toward, and so can never leave the canvas.
          const room=rightward ? (W - tx - LABEL_MARGIN) : (tx - LABEL_MARGIN);
          // the name carries its call sites when there is more than one
          const label=N[r.j].id.split("/").pop()+(r.sites>1?' ×'+r.sites:'');
          s+='<text x="'+tx+'" y="'+(y+4)+'" '+(rightward?'':'text-anchor="end" ')+
             'font-family="\'JetBrains Mono\',monospace" font-size="9.5" fill="var(--ink)" data-lib="'+r.j+'" style="cursor:pointer">'+
             esc(fit(label, room, 9.5, true))+'</text>'; }
      });
      a0+=span;
    });
    // seed
    s+='<circle cx="'+cx+'" cy="'+cy+'" r="16" fill="var(--gold)"/>';
    // centred on the seed, so the room is whichever side is nearer an edge.
    // The name IS the seed's Library door here, as every neighbour name on
    // this pane is its own: a separate centred line would land on the inner
    // ring, and the legend already tells a reader a name opens the Library.
    s+='<text x="'+cx+'" y="'+(cy+34)+'" text-anchor="middle" font-family="\'JetBrains Mono\',monospace" font-size="13" font-weight="700" fill="var(--ink)" data-lib="'+this.seed+'" style="cursor:pointer">'+
       esc(fit(seed.id.split("/").pop(),
               2*(Math.min(cx, W-cx) - LABEL_MARGIN), 13, true))+'</text>';
    s+=wholeMapDoor(cx, cy+50);
    s+='<text x="20" y="'+(H-16)+'" font-size="10.5" fill="var(--dim)">closer ring = stronger link · filled dot = points at the seed · hollow = the seed reaches it · sectors = folders · click a name to open it in the Library, a dot to re-aim the graph</text>';
    return s+'</svg>';
  }

  /* ---- RADIAL: the classic starburst — one circle, inbound on the left
     half, outbound on the right, ordered by strength from the top.
     Distinct from Orbit on purpose: Orbit sorts into folder sectors with
     strength as ring distance; Radial answers "how much, at a glance". ---- */
  _radialSVG(g){
    const N=this.data.nodes, seed=N[this.seed], FC=this.folderColor, esc=escMarkup;
    const W=1100, H=620, cx=W/2, cy=H/2, R=225;
    const IN=[...g.IN.values()].sort((a,b)=>b.w-a.w);
    const OUT=g.OUT.slice();
    if(!IN.length&&!OUT.length)
      return '<div class="sg-empty">No proven edges on this seed.</div>';
    let s='<svg viewBox="0 0 '+W+' '+H+'" xmlns="http://www.w3.org/2000/svg" '+
      'style="width:100%;height:auto;display:block" font-family="\'DM Sans\',sans-serif">'+this._arrowDefs();
    s+='<circle cx="'+cx+'" cy="'+cy+'" r="'+R+'" fill="none" stroke="var(--line)" stroke-dasharray="3 6"/>';
    s+='<text x="'+(cx-R-10)+'" y="40" text-anchor="end" font-size="11" letter-spacing="1.2" fill="var(--dim)">POINTS AT THE SEED · '+IN.length+'</text>';
    s+='<text x="'+(cx+R+10)+'" y="40" font-size="11" letter-spacing="1.2" fill="var(--dim)">THE SEED REACHES · '+OUT.length+'</text>';
    const place=(list, leftSide)=>{
      list.forEach((r,k)=>{
        const t=(k+0.5)/Math.max(1,list.length);   // 0..1, strongest at the top
        const angle = leftSide
          ? (Math.PI/2 + t*Math.PI)   // left half: 90° sweeping down to 270°
          : (Math.PI/2 - t*Math.PI);  // right half: 90° sweeping down to -90°
        const gx = cx + Math.cos(angle) * R;
        const gy = cy - Math.sin(angle) * R;
        const col=FC[N[r.j].f]||"#8b96a8";
        const wdt=Math.min(3.2, 0.6+Math.log(1+r.w)*0.9);
        // left half points at the seed, so those lines are drawn from the
        // node INTO the seed (arrow at the rim); right half draws outward
        const dl=Math.max(1,Math.hypot(gx-cx,gy-cy)), sx=cx+(gx-cx)/dl*22, sy=cy+(gy-cy)/dl*22;
        s+= leftSide
          ? '<line x1="'+gx+'" y1="'+gy+'" x2="'+sx+'" y2="'+sy+'" stroke="'+col+'" stroke-width="'+wdt+'" stroke-opacity=".42" marker-end="url(#sg-ah)"/>'
          : '<line x1="'+cx+'" y1="'+cy+'" x2="'+gx+'" y2="'+gy+'" stroke="'+col+'" stroke-width="'+wdt+'" stroke-opacity=".42" marker-end="url(#sg-ah)"/>';
        const nr=3+Math.min(4,Math.log(1+r.w)*1.5);
        s+='<circle cx="'+gx+'" cy="'+gy+'" r="'+nr+'" fill="'+col+'" data-seed="'+r.j+'" style="cursor:pointer"/>';
        if(k<8){
          const right = gx>=cx;
          const tx = gx+(right?8:-8);
          // open canvas again: the label is budgeted to the drawing's edge on
          // the side it grows toward, so it cannot run off the starburst
          const room = right ? (W - tx - LABEL_MARGIN) : (tx - LABEL_MARGIN);
          // the name carries its call sites when there is more than one
          const label = N[r.j].id.split("/").pop()+(r.sites>1?' ×'+r.sites:'');
          s+='<text x="'+tx+'" y="'+(gy+4)+'" '+(right?'':'text-anchor="end" ')+
             'font-family="\'JetBrains Mono\',monospace" font-size="9.5" fill="var(--ink)" data-lib="'+r.j+'" style="cursor:pointer">'+
             esc(fit(label, room, 9.5, true))+'</text>'; }
      });
    };
    place(IN, true); place(OUT, false);
    s+='<circle cx="'+cx+'" cy="'+cy+'" r="16" fill="var(--gold)"/>';
    // centred on the seed, so the room is whichever side is nearer an edge.
    // The name carries the seed's Library door, for the reason the orbit
    // view gives: on open canvas a name is already the pane's own door.
    s+='<text x="'+cx+'" y="'+(cy+36)+'" text-anchor="middle" font-family="\'JetBrains Mono\',monospace" font-size="13" font-weight="700" fill="var(--ink)" data-lib="'+this.seed+'" style="cursor:pointer">'+
       esc(fit(seed.id.split("/").pop(),
               2*(Math.min(cx, W-cx) - LABEL_MARGIN), 13, true))+'</text>';
    s+=wholeMapDoor(cx, cy+52);
    s+='<text x="20" y="'+(H-16)+'" font-size="10.5" fill="var(--dim)">one circle · strongest at the top · left half points at the seed, right half is reached by it · colour = folder · click a name to open it in the Library, a dot to re-aim the graph</text>';
    return s+'</svg>';
  }

  /* ---- TABLE: no drawing at all — every neighbour as a sortable row.
     "A diagram of N nodes is a picture of a problem; a table of N rows
     is an answer." Never degrades as the repo grows. ---- */
  _tableHTML(g){
    const N=this.data.nodes, FC=this.folderColor, esc=escMarkup;
    const rows=[];
    g.IN.forEach(r=>rows.push({...r, dir:"in"}));
    g.OUT.forEach(r=>rows.push({...r, dir:"out"}));
    // the most call sites first, the number the Sites column prints
    rows.sort((a,b)=>b.sites-a.sites || N[a.j].id.localeCompare(N[b.j].id));
    if(!rows.length) return '<div class="sg-empty">No proven edges on this seed.</div>';
    let h='<div class="sg-twrap"><table class="sg-t"><thead><tr>'+
      '<th>#</th><th>File</th><th>Folder</th><th>Direction</th>'+
      '<th>Relationship</th><th class="sg-num">Sites ↓</th><th></th></tr></thead><tbody>';
    rows.forEach((r,k)=>{ const n=N[r.j], col=FC[n.f]||"#8b96a8";
      h+='<tr><td class="sg-dim">'+(k+1)+'</td>'+
        '<td><span class="sg-monolink" data-lib="'+r.j+'" role="button" tabindex="0">'+
          esc(n.id.split("/").pop())+'</span></td>'+
        '<td><span class="sg-dotc" style="background:'+col+'"></span>'+esc(n.f)+'</td>'+
        '<td class="sg-dim">'+(r.dir==="in"?"→ points at the seed":"← the seed reaches it")+'</td>'+
        '<td class="sg-dim">'+(r.call?"calls":"include")+'</td>'+
        // the call sites the Filter's minimum compares; an include alone has none
        '<td class="sg-num">'+(r.call ? esc(r.sites) : '')+'</td>'+
        '<td><span class="sg-monolink" data-seed="'+r.j+'" role="button" tabindex="0">re-seed →</span></td></tr>'; });
    // the foot counts what the rows show, which the Filter may have narrowed
    h+='</tbody></table>'+
      '<div class="sg-tfoot">'+countNoun(rows.length, 'proven neighbour', 'proven neighbours')+' shown · sorted by '+
      'call sites · a table never gets worse as the repo grows · click a name '+
      'to open it in the Library, re-seed to re-aim the graph</div></div>';
    return h;
  }

  /* The LEDGER view: the seed's proven neighbours as text columns, with no line drawn.
     Logic: when no file carries a numeric depth the columns are file families, the
     fuller first, and a sentence says so; the page data build_data writes carries no
     depth, so this is the drawing the page shows. When a node does carry one, the
     columns are its layers, ordered by depth so the importing layers come first and
     a layer no import reaches comes last. Each neighbouring file is one row, naming each direction it
     is linked in with that direction's own kinds of link: "include" when an include
     links it, and its call sites when calls do, never the two summed into one number,
     because an include weighs 1 in the page data. A file listed for one direction still
     names its other direction when the Filter's minimum of call sites hides that one,
     marked as below the minimum, so a file linked both ways never reads as one-way. Each column is a one-column table
     headed by its name and its count of files, so its containment is the cell's; each
     row holds the file's Library door and its re-seed door in sibling cells, because the click handler reads data-lib
     before data-seed and a nested re-seed would open the Library instead.
     @param g: the seed's filtered neighbourhood, as _neigh() returns it (object)
     @return: the view's markup, or the no-edges sentence (string) */
  _ledgerHTML(g){
    const N=this.data.nodes, esc=escMarkup;
    // one row per neighbouring file, holding its _neigh() entry for each direction it is linked in
    const byFile=new Map();
    const add=(r,dir)=>{ const f=byFile.get(r.j)||{j:r.j, inbound:null, outbound:null};
      f[dir]=r; byFile.set(r.j, f); };
    g.IN.forEach(r=>add(r,"inbound"));
    g.OUT.forEach(r=>add(r,"outbound"));
    // a direction under the Filter's minimum joins only a file already listed, marked
    // as below it, so a file linked both ways never reads as linked one way
    const below=(r,dir)=>{ const f=byFile.get(r.j);
      if(f && !f[dir]) f[dir]={...r, below:true}; };
    g.belowIn.forEach(r=>below(r,"inbound"));
    g.belowOut.forEach(r=>below(r,"outbound"));
    const rows=[...byFile.values()];
    // the includes the scan matched to or from the seed by name but could not
    // prove, counted per file and only for a file no row already lists, in the
    // words Lanes uses for them; empty when there are none
    const unpOut=g.unprovenTargets, unpIn=g.unprovenImporters;
    const unproven=[unpOut>0 ? '+'+countNoun(unpOut, 'unproven target', 'unproven targets')+' · matched, not proven' : '',
      unpIn>0 ? '+'+countNoun(unpIn, 'unproven importer', 'unproven importers')+' · matched, not proven' : ''].filter(Boolean).join('; ');
    if(!rows.length) return '<div class="sg-empty">No proven edges on this seed.'+
      (unproven ? ' '+unproven : '')+'</div>';
    // one direction's kinds of link, worded as the Library's Connections words a
    // file: "include" when an include links it, "calls ×N sites" when calls do
    const kinds=d=>[d.inc ? 'include' : '',
      d.call ? 'calls ×'+esc(d.sites)+' '+countWord(d.sites, 'site', 'sites') : ''].filter(Boolean).join(' · ');
    // a row's second line: each direction the file is linked in, with that direction's
    // kinds, and the Filter's minimum named on a direction that falls under it
    const way=(words,d)=>words+' · '+kinds(d)+
      (d.below ? ' · below the Filter\'s minimum of '+countNoun(this.filter.minW, 'call site', 'call sites') : '');
    // a row's call sites over both directions, the number its column sorts by
    const sitesOf=r=>(r.inbound ? r.inbound.sites : 0)+(r.outbound ? r.outbound.sites : 0);
    const said=r=> r.inbound && r.outbound
      ? '↔ '+way('points at the seed', r.inbound)+'; '+way('the seed reaches it', r.outbound)
      : r.inbound ? '→ '+way('points at the seed', r.inbound) : '← '+way('the seed reaches it', r.outbound);
    // layers only when the run measured a depth for at least one file
    const byLayer=N.some(n=>typeof n.depth==="number");
    // a column's key: the file's layer when depths were measured, else its family
    const keyOf=n=>String((byLayer ? n.layer : n.fam) ?? "");
    const cols=new Map();
    rows.forEach(r=>{ const n=N[r.j], key=keyOf(n);
      const col=cols.get(key)||{key:key, depth:(byLayer && typeof n.depth==="number") ? n.depth : null, rows:[]};
      col.rows.push(r); cols.set(key, col); });
    // by layer: measured depths first, importer before imported, then by name;
    // by family: the fuller column first, then by name
    const ordered=[...cols.values()].sort((a,b)=> byLayer
      ? ((a.depth===null)-(b.depth===null) || (a.depth??0)-(b.depth??0) || a.key.localeCompare(b.key))
      : (b.rows.length-a.rows.length || a.key.localeCompare(b.key)));
    // a family's display name, from the page's own taxonomy rows
    const famName=k=>((this.data.families||[]).find(f=>f.key===k)||{}).name||k;
    let h='<div class="sg-l-wrap">';
    // the sentence says how the columns are grouped and nothing about what the run
    // measured: the run's layers live in a file this page does not read
    if(!byLayer) h+='<div class="sg-l-note">The Ledger groups the neighbours by file family.</div>';
    h+='<div class="sg-l-cols">';
    ordered.forEach(col=>{
      col.rows.sort((a,b)=>sitesOf(b)-sitesOf(a) || N[a.j].id.localeCompare(N[b.j].id));
      const head = byLayer
        ? esc(col.key||"(root)")+(col.depth===null?' <span class="sg-dim">· no import reaches it</span>':' <span class="sg-dim">· depth '+esc(col.depth)+'</span>')
        : 'family: '+esc(famName(col.key)||"none");
      h+='<table class="sg-t sg-l-col" '+(byLayer?'data-layer':'data-family')+'="'+esc(col.key)+'">'+
         '<thead><tr><th class="sg-l-head" colspan="2">'+head+' · <span class="sg-l-n">'+col.rows.length+'</span></th></tr></thead><tbody>';
      // a row names its file by the label the page computed over the whole run,
      // so two files sharing a base name never read alike
      col.rows.forEach(r=>{ const n=N[r.j];
        h+='<tr class="sg-l-row"><td><span class="sg-monolink" data-lib="'+r.j+'" role="button" tabindex="0">'+
           esc(n.label)+'</span>'+
           '<div class="sg-dim">'+said(r)+'</div></td>'+
           '<td><span class="sg-monolink" data-seed="'+r.j+'" role="button" tabindex="0">re-seed →</span></td></tr>'; });
      h+='</tbody></table>'; });
    // the foot counts the files shown, which the Filter may have narrowed
    h+='</div><div class="sg-tfoot">'+countNoun(rows.length, 'proven neighbour', 'proven neighbours')+' shown in '+
       (byLayer ? countNoun(ordered.length, 'layer', 'layers')+' · importer layers first'
                : countNoun(ordered.length, 'family', 'families'))+
       (unproven ? ' · '+unproven : '')+
       ' · no line is drawn · click a name to open it in the Library</div></div>';
    return h;
  }

  /* ---- FAN: inbound columns above, trunks converge on the seed ---- */
  _fanSVG(g){
    const N=this.data.nodes, seed=N[this.seed], FC=this.folderColor, esc=escMarkup;
    const SHOW_COLS=5, SHOW_FILES=3;
    const cols=g.lanes.slice(0,SHOW_COLS);
    const rest=g.lanes.slice(SHOW_COLS);
    const restCount=rest.reduce((s,L)=>s+L.files.length,0);
    const nCols=cols.length+(restCount?1:0);
    const W=1200, colW=170, gap=(W-120-nCols*colW)/Math.max(1,nCols-1);
    const colH=30+SHOW_FILES*26+26;
    const H=colH+300;
    // the seed block sits far enough off the bottom for its own legend:
    // one line per LEGEND_LINES below the card, at LEGEND_LH apart. The
    // block's offset from H is derived from those two constants, so every
    // legend line stays on the canvas; a line drawn past H would sit in the
    // markup, invisible on screen.
    const LEGEND_LINES=2, LEGEND_LH=14;
    const seedX=W/2, seedY=H-70-(LEGEND_LINES-1)*LEGEND_LH;

    let s='<svg viewBox="0 0 '+W+' '+H+'" xmlns="http://www.w3.org/2000/svg" '+
          'style="width:100%;height:auto;display:block" font-family="\'DM Sans\',sans-serif">'+this._arrowDefs();
    const colX=k=>60+k*(colW+gap);

    // trunks: colour = the column's folder (the far end from the seed)
    for(let k=0;k<nCols;k++){
      const isRest=k>=cols.length;
      const L=isRest?null:cols[k];
      const x=colX(k)+colW/2, yA=40+colH;
      const w=isRest?2.5:Math.min(16, 2+Math.log2(1+L.total)*2.4);
      const col=isRest?"var(--dim)":FC[L.f];
      s+='<path d="M '+x+' '+yA+' C '+x+' '+(yA+120)+' '+seedX+' '+(seedY-120)+' '+seedX+' '+(seedY-14)+'" '+
         markupAttrs({fill:"none", stroke:col, "stroke-width":w, "stroke-opacity":".55",
                      "stroke-linecap":"round"})+
         (isRest?' stroke-dasharray="3 4"':'')+' marker-end="url(#sg-ah)"/>';
    }

    // columns
    cols.forEach((L,k)=>{ const x=colX(k), col=FC[L.f];
      s+='<text x="'+x+'" y="30" font-size="11.5" font-weight="700" fill="'+col+'">'+
         esc(L.f)+' · '+L.files.length+'</text>';
      L.files.slice(0,SHOW_FILES).forEach((r,m)=>{ const yy=44+m*26;
        s+='<rect x="'+x+'" y="'+yy+'" width="'+colW+'" height="21" rx="4" fill="var(--panel)" stroke="var(--line2)" data-seed="'+r.j+'" style="cursor:pointer"/>';
        // the column card's own width decides the room, inset both sides
        s+='<text x="'+(x+8)+'" y="'+(yy+15)+'" font-family="\'JetBrains Mono\',monospace" font-size="10" fill="var(--ink)" data-lib="'+r.j+'" style="cursor:pointer">'+
           esc(fit(N[r.j].id.split("/").pop(), colW-16, 10, true))+'</text>'; });
      if(L.files.length>SHOW_FILES){ const yy=44+SHOW_FILES*26;
        s+='<rect x="'+x+'" y="'+yy+'" width="'+colW+'" height="21" rx="4" fill="none" stroke="var(--line2)" stroke-dasharray="4 3"/>'+
           '<text x="'+(x+8)+'" y="'+(yy+15)+'" font-size="10" fill="var(--muted)">+'+
           (L.files.length-SHOW_FILES)+' more</text>'; } });
    if(restCount){ const x=colX(cols.length);
      s+='<text x="'+x+'" y="30" font-size="11.5" font-weight="700" fill="var(--dim)">'+countNoun(rest.length, 'other folder', 'other folders')+'</text>'+
         '<rect x="'+x+'" y="44" width="'+colW+'" height="21" rx="4" fill="none" stroke="var(--line2)" stroke-dasharray="4 3"/>'+
         '<text x="'+(x+8)+'" y="59" font-size="10" fill="var(--muted)">'+countNoun(restCount, 'file', 'files')+'</text>'; }

    // Seed box. The rows below are spaced by what the taller label's own box
    // needs: the filename draws at 15px and its box reaches about 6px under
    // its baseline, while the link under it reaches about 10px above its own,
    // so a 12px baseline gap would put the two on top of each other and 17
    // clears them. The box is sized to match.
    s+='<rect x="'+(seedX-130)+'" y="'+(seedY-14)+'" width="260" height="70" rx="8" fill="var(--panel)" stroke="var(--gold)" stroke-width="1.5"/>';
    s+='<text x="'+(seedX-114)+'" y="'+(seedY+6)+'" font-size="9.5" letter-spacing="1.2" fill="var(--dim)">SEED · '+g.IN.size+' IN</text>';
    // the seed box runs seedX-130 to seedX+130 and the name starts 16 in,
    // so the room is the box less that inset on each side
    // as in the lanes card: the name's room is the box's 228px less what the
    // door on its row measures, so a long filename cannot reach the door
    s+='<text x="'+(seedX-114)+'" y="'+(seedY+30)+'" font-family="\'JetBrains Mono\',monospace" font-size="15" font-weight="700" fill="var(--ink)">'+
       esc(fit(seed.id.split("/").pop(), seedDoorRoom(228), 15, true))+'</text>';
    s+='<text x="'+(seedX+114)+'" y="'+(seedY+30)+'" text-anchor="end" font-size="10" '+
       'font-weight="700" fill="var(--accent)" data-lib="'+this.seed+'" '+
       'style="cursor:pointer">'+SEED_DOOR+'</text>';
    // The legend sits under the card at the drawing's own left margin and
    // is FITTED to the drawing's width less a margin on each side, so a
    // sentence longer than that room is cut by the fit rather than running
    // off the canvas. It names the folder door with the mark itself, which
    // says which affordance is meant in fewer characters than words can.
    // Two lines, because a second line adds room rather than taking it
    // from the first.
    s+='<text x="'+LABEL_MARGIN+'" y="'+(seedY+66)+'" font-size="10" fill="var(--dim)">'+
       esc(fit("the fan reads the INBOUND story — switch to Lanes for both directions · click a name to open it in the Library, a card to re-aim the graph",
               W-2*LABEL_MARGIN, 10, false))+'</text>';
    s+='<text x="'+LABEL_MARGIN+'" y="'+(seedY+80)+'" font-size="10" fill="var(--dim)">'+
       esc(fit(SEED_FOLDER+" copies the path to the folder this file lives in",
               W-2*LABEL_MARGIN, 10, false))+'</text>';
    s+='<text x="'+(seedX-114)+'" y="'+(seedY+47)+'" font-size="10.5" font-weight="700" fill="var(--accent)" '+
       'data-open-whole="1" style="cursor:pointer">↗ Whole map</text>';
    // the folder door at the far end of the same row, so the card's two
    // affordances sit apart rather than beside one another
    s+=seedFolderMark(this.data.root, seed.id, seedX+114, seedY+47, "end");
    s+='</svg>';
    return s;
  }
}
