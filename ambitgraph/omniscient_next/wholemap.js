/* The whole-map view module. Architecture constraints: one view,
   one class, CSS prefixed to this module, public surface only. */
/* WholeMap — the whole-graph view, as its own module.

   THE ONE SECRET THIS MODULE HIDES: how the entire repository is
   laid out, drawn and dived — layout, camera, depth levels, the
   gravity mass, label dealing, tracing, the orphan ring. Nothing
   outside this file knows any of that.

   PUBLIC SURFACE (the whole contract — anything else is internal):
     new WholeMap(containerEl, data)   data = {repo, run, engine,
                                        nodes, edges, folders}
     .flyToFile(query)   -> bool       search: fly to best match
     .fitAll()                         camera to the floor view
     .onFileSelect = (fileId) => {}    fires when a file becomes the mass
     .onFileLibrary = (fileId) => {}   the focus card's Library door
     .onFileOpen   = (fileId) => {}    fires on double-click — the door
                                       another view (the Graph) opens through
     .setFloorMultiplier(m)            clamps m to [0.5, 1]; the zoom-out
                                       floor becomes fitScale * m, so a
                                       caller drawing its own HUD over the
                                       map may relax how far out the
                                       camera is allowed to go
     .gather(fileIds, worldPoint)      moves the named nodes onto a
                                       spiral around worldPoint, eased,
                                       remembering each one's settled
                                       position; a standing gather OR a
                                       standing focus is absorbed first
                                       (snapped home, its card closed)
     .release()                        eases every gathered node back to
                                       its own settled position
     .cardObstacles = () => [{left,top,right,bottom}, ...]
                                       optional, and the OPT-IN that
                                       switches the focus card to corner
                                       placement: registering a provider
                                       (even one returning no rects)
                                       moves the card to the least-
                                       overlap stage corner, its rects
                                       joining the stage's own furniture
                                       in the scoring. Unregistered, the
                                       card keeps its original adjacent
                                       placement beside the focused
                                       node; a throwing provider adds
                                       no rects but corner mode holds.
     .destroy()

   Behavioural invariants: nodes never drift — layout settles offscreen,
   then freezes; motion runs once per user action; zoom-out floors
   at fit (or at fit * the caller's own floor multiplier); diving deep
   onto a file makes it a MASS that pulls its connections into view
   (stronger links orbit closer); the auto-mass judgment waits out any
   camera flight and judges on arrival, so a flight toward a focused
   file never releases that focus in transit; the focus card always
   keeps its original adjacent placement beside the focused node
   unless the caller has registered cardObstacles — that registration
   opts the card into corner placement: the stage corner with the
   least overlap against obstacles (the stage's own furniture plus the
   caller's rects), ties breaking toward the corner farthest from the
   focused node, inset a fixed 12px, covering the focused node never
   and the furniture only when every corner is occupied, re-picking
   only once the node drifts within 120px of the card; a gather moves
   only the
   nodes it was
   given, once, then leaves them frozen exactly like every other settled
   node; a focus and a gather never stand together — whichever starts
   second absorbs the first synchronously, snapping its nodes home, so
   every release lands on settled positions whatever the click order;
   each edge half wears the FAR end's colour; labels re-deal per
   depth; orphans are drawn, never hidden; chips computed from the data.

   THE FLOOR. Past FILES the level is FUNCTIONS: the file nearest the
   stage centre opens, in an opaque panel hung from its own dot, into one
   box per function or method it defines, its name on one line (cut in
   the middle when too long) and its line and mark on the next, with a
   line for each call between two of them (dashed when matched by name
   only) routed through the gaps between the boxes so it crosses none, a
   mark on a box whose calls the scan did not trace (in the Inside view
   badge's words) or whose name another definition speaks for, a stub for
   each call that leaves the file naming the file it reaches, the floor's
   sentence where there is nothing to draw or the scan recorded no call
   between the functions, and a counted note for each measured thing it
   does not draw: functions and called files the stage has no room for,
   calls from other files into these functions, recorded in-file calls
   with no box to start from, calls to a name the file defines more than
   once, function bodies the scan could not match to one definition, and
   boxes whose calls were not traced. The panel fits the stage clear of
   the level label and the controls down its right; while it is open the
   stage hint is hidden and the focus card keeps off it. Its head paints
   the file's path, cut from its start when too long, and the function
   count on its own, in the theme's ink. Every scanned file name it paints
   among its own words sits inside a first-strong isolate. The model is
   InsideView.floorModel's, so it opens only when the page serves that
   class and the file's node carries its rows (fns, others, shapes,
   shapes_refused, fn_note, label, and data.kinds), as the composed page's
   payload does; otherwise nothing opens. */
"use strict";

// the media query a reader's system answers when it asks for less motion:
// the map then jumps where it would fly and snaps where it would ease
const REDUCED_MOTION_QUERY = "(prefers-reduced-motion: reduce)";

class WholeMap {
  constructor(container, data) {
    const self = this;
    this.container = container;
    this.onFileSelect = null;

    /* ---------- DOM this view owns ---------- */
    container.innerHTML =
      '<div class="wm-stage">' +
      '  <canvas></canvas>' +
      '  <div class="wm-level">YOU ARE AT · <b>ISLANDS</b></div>' +
      '  <div class="wm-zoomctl">' +
      '    <span class="sh-btn" data-z="in" role="button" tabindex="0" aria-label="zoom in">+</span>' +
      '    <span class="sh-btn" data-z="out" role="button" tabindex="0" aria-label="zoom out">−</span>' +
      '    <span class="sh-btn" data-z="fit" role="button" tabindex="0" aria-label="fit" title="fit — the zoom-out floor">⊙</span>' +
      '  </div>' +
      '  <div class="wm-hint"><b>Wheel</b> dives (floor = everything visible) · <b>drag</b> pans ·' +
      '    <b>dive deep onto a file</b> and it becomes a mass on its own — its connections' +
      '    gravitate into view · <b>click a dot</b> does the same anywhere · <b>Esc / click space</b>' +
      '    releases · each edge half wears the far end’s colour · nothing moves on its own ·' +
      '    measured from the code alone: no model, no network</div>' +
      '  <div class="wm-keybtn" role="button" tabindex="0">Key</div>' +
      '  <div class="wm-key" hidden><b>KEY</b>' +
      '    <span>dashed = matched, not proven</span>' +
      '    <span>arrowhead = direction</span>' +
      '    <span>include (compile-time merge)</span>' +
      '    <span>calls (×N call sites)</span>' +
      '    <span>colour = the folder (chips below)</span></div>' +
      '  <div class="wm-card"><div class="wm-card-n"></div><div class="wm-card-m"></div>' +
      '    <div class="wm-card-go" data-go="graph" role="button" tabindex="0">Open in Graph →</div>' +
      '    <div class="wm-card-go" data-go="library" role="button" tabindex="0">Open in Library →</div></div>' +
      '</div>' +
      '<div class="wm-chips"><span class="wm-lbl">FOLDERS · TAP TO TRACE</span></div>';

    const stage = container.querySelector(".wm-stage");
    const cv = container.querySelector("canvas");
    const ctx = cv.getContext("2d");
    const lvlEl = container.querySelector(".wm-level b");
    const card = container.querySelector(".wm-card");
    const cardN = container.querySelector(".wm-card-n");
    const cardM = container.querySelector(".wm-card-m");
    const chipbar = container.querySelector(".wm-chips");
    // the focus card's arrow takes the selected file into the Graph view
    const keyEl = container.querySelector(".wm-key");
    // the stage's usage hint, hidden while a file is open into its functions
    const hintEl = container.querySelector(".wm-hint");
    container.querySelector(".wm-keybtn").onclick = () => {
      keyEl.hidden = !keyEl.hidden;
    };
    // each door names its view in data-go; a click or an Enter/Space on the
    // focused door hands the focused file to that view's own callback
    const doors = { graph: () => self.onFileOpen, library: () => self.onFileLibrary };
    container.querySelectorAll(".wm-card-go").forEach((door) => {
      const open = () => {
        const callback = doors[door.dataset.go] && doors[door.dataset.go]();
        if (focus >= 0 && typeof callback === "function") callback(N[focus].id);
      };
      door.onclick = open;
      door.onkeydown = keyHandler(PRESS_KEYS, (e) => { e.preventDefault(); open(); });
    });

    /* ---------- theme palette (canvas side of the light/dark switch) ---------- */
    // boxBg is opaque: an open file's function and stub boxes are filled
    // with it, so nothing drawn under a box shows through it
    const THEMES = {
      dark:  { bg:"#0b0e14", star:"rgba(139,150,168,.35)",
               labelBg:"rgba(11,14,20,.78)", labelFg:"#cfd6e0", boxBg:"#121722", tint:"14" },
      light: { bg:"#f4f5f7", star:"rgba(109,118,131,.35)",
               labelBg:"rgba(255,255,255,.85)", labelFg:"#2a3038", boxBg:"#ffffff", tint:"22" },
    };
    let PALETTE = THEMES.dark;

    /* ---------- deterministic rng ---------- */
    function mulberry32(a){return function(){a|=0;a=a+0x6D2B79F5|0;
      let t=Math.imul(a^a>>>15,1|a);t=t+Math.imul(t^t>>>7,61|t)^t;
      return((t^t>>>14)>>>0)/4294967296}}
    const rnd = mulberry32(42);

    /* ---------- palette per folder ---------- */
    const PAL = ["#6ea8ff","#ff7d9e","#8b96a8","#a78bfa","#45d6c2","#66d17a",
                 "#f0a05a","#7fd4e8","#c9a2ff","#e8748f","#9fb6c9"];
    const folderColor = {};
    data.folders.forEach((f,i)=>folderColor[f[0]] = PAL[i % PAL.length]);

    /* ---------- graph prep ---------- */
    const N = data.nodes, E = data.edges;
    const conn = N.map(()=>[]);
    E.forEach(e=>{ if(e.k!=="unp"){ conn[e.s].push(e); conn[e.t].push(e);} });
    const orphans = [], live = [];
    N.forEach((n,i)=> (n.d>0 ? live : orphans).push(i));
    /* Density rule — ONE formula shared with ambit_map so the two never
       drift into separate hand-tunings: the well pull scales with the LIVE
       population so folder clustering survives real-corpus density.
       INPUT: live.length = nodes with d > 0 (the payload's own d field, the
       exact split two lines up). The divisor 209 is the live population the
       base pull 0.012 is calibrated at: at that density live/209 === 1 and
       the pull is exactly the base constant. */
    const WELL_K = 0.012 * (live.length / 209);

    /* ---------- layout: folder wells + springs, settled offscreen ---------- */
    const W = 2000, H = 1400;
    const wells = {};
    { const fs = data.folders.map(f=>f[0]);
      const spots = [[.42,.38],[.68,.36],[.30,.66],[.56,.68],[.80,.62],[.20,.40],
                     [.46,.20],[.72,.18],[.86,.40],[.34,.86],[.62,.88]];
      /* Well-table overflow — ONE lattice shared with ambit_map:
         the fixed SPOTS table holds eleven wells, so without this a
         twelfth group would silently reuse group one's well (eleven
         arbitrary buckets wearing a grouping's name). Mirrors
         ambit_map/layout.py's well_spot — a van der Corput sequence using
         integer arithmetic only (no trig, no PRNG) so both sides stay
         deterministic; the values match hand-computed ones
         (vdc(1,2)=.5, (2,2)=.25, (3,2)=.75). The Math.floor here is the
         Python floor division and is load-bearing. The i < spots.length
         branch keeps the fixed table for the first eleven groups, so any
         corpus of <=11 groups lays out exactly as the table places it.
         Margins .08+.84 bracket the fixed table's own span, chosen
         structurally rather than tuned to a target image. A folder-keyed
         payload rarely exceeds the table; this path covers one that
         does. */
      function vdc(i, base){ let out=0, f=1/base;
        while(i>0){ out += (i % base) * f; i = Math.floor(i/base);
          f /= base; }
        return out; }
      function wellSpot(i){
        if (i < spots.length) return spots[i];
        const j = i - spots.length + 1;
        return [0.08 + 0.84*vdc(j,2), 0.08 + 0.84*vdc(j,3)]; }
      fs.forEach((f,i)=>{ const s = wellSpot(i);
        wells[f] = {x:s[0]*W, y:s[1]*H}; }); }
    N.forEach(n=>{ const w = wells[n.f];
      n.x = w.x + (rnd()-0.5)*260; n.y = w.y + (rnd()-0.5)*260; n.vx=0; n.vy=0; });

    function tick(alpha){
      for(let a=0;a<live.length;a++){ const i=live[a], p=N[i];
        for(let b=a+1;b<live.length;b++){ const j=live[b], q=N[j];
          let dx=p.x-q.x, dy=p.y-q.y; let d2=dx*dx+dy*dy;
          if(d2<1) {dx=rnd()-0.5; dy=rnd()-0.5; d2=1;}
          if(d2<32000){ const f=alpha*900/d2;
            p.vx+=dx*f; p.vy+=dy*f; q.vx-=dx*f; q.vy-=dy*f; } } }
      E.forEach(e=>{ if(e.k==="unp")return; const p=N[e.s], q=N[e.t];
        const dx=q.x-p.x, dy=q.y-p.y, d=Math.sqrt(dx*dx+dy*dy)||1;
        const want = 90 - Math.min(30, e.w*3);
        const f = alpha*0.02*(d-want)/d;
        p.vx+=dx*f; p.vy+=dy*f; q.vx-=dx*f; q.vy-=dy*f; });
      live.forEach(i=>{ const n=N[i], w=wells[n.f];
        n.vx += (w.x-n.x)*alpha*WELL_K; n.vy += (w.y-n.y)*alpha*WELL_K; });
      live.forEach(i=>{ const n=N[i];
        n.x+=n.vx*=0.82; n.y+=n.vy*=0.82; });
    }
    for(let t=0;t<260;t++) tick(1 - t/300);   // settles silently; frozen forever after

    /* orphans: a dim ring around the settled content — drawn, never hidden */
    { let minx=1e9,miny=1e9,maxx=-1e9,maxy=-1e9;
      live.forEach(i=>{const n=N[i]; minx=Math.min(minx,n.x);maxx=Math.max(maxx,n.x);
        miny=Math.min(miny,n.y);maxy=Math.max(maxy,n.y);});
      const cx=(minx+maxx)/2, cy=(miny+maxy)/2;
      const rx=(maxx-minx)/2+180, ry=(maxy-miny)/2+140;
      orphans.forEach((i,k)=>{ const a = (k/orphans.length)*Math.PI*2 + 0.35;
        N[i].x = cx + Math.cos(a)*rx*(0.98+rnd()*0.14);
        N[i].y = cy + Math.sin(a)*ry*(0.98+rnd()*0.14); }); }

    const stars = []; for(let i=0;i<70;i++) stars.push([rnd()*W, rnd()*H, rnd()*1.2+0.4]);

    /* ---------- camera ---------- */
    let dpr=1, vw=0, vh=0;
    const cam = {x:W/2, y:H/2, s:0.5};
    let fitScale = 0.5;
    function computeFit(){ let minx=1e9,miny=1e9,maxx=-1e9,maxy=-1e9;
      N.forEach(n=>{minx=Math.min(minx,n.x);maxx=Math.max(maxx,n.x);
        miny=Math.min(miny,n.y);maxy=Math.max(maxy,n.y);});
      const pad=80;
      fitScale=Math.min(vw/(maxx-minx+pad*2), vh/(maxy-miny+pad*2));
      return {x:(minx+maxx)/2, y:(miny+maxy)/2}; }
    const MAXZOOM_MULT = 60;
    // from this multiple of the fit the level is FUNCTIONS (see the floor)
    const FUNCTIONS_ZOOM = 22;
    // the zoom-out floor's own multiplier on fitScale, set through
    // setFloorMultiplier below; 1 is the map's own floor (never past fit)
    let floorMult = 1;
    function clampCam(){ cam.s=Math.max(fitScale*floorMult, Math.min(fitScale*MAXZOOM_MULT, cam.s)); }
    function toScreen(x,y){ return {x:(x-cam.x)*cam.s+vw/2, y:(y-cam.y)*cam.s+vh/2}; }
    function toWorld(x,y){ return {x:(x-vw/2)/cam.s+cam.x, y:(y-vh/2)/cam.s+cam.y}; }

    const reduced = matchMedia(REDUCED_MOTION_QUERY).matches;
    let anim=null;
    function flyTo(x,y,s,ms){ if(reduced||ms<=0){cam.x=x;cam.y=y;cam.s=s;clampCam();
        requestDraw();scheduleAuto();return;}
      const from={x:cam.x,y:cam.y,s:cam.s}, t0=performance.now();
      anim={step(now){ let t=Math.min(1,(now-t0)/ms); t=1-Math.pow(1-t,3);
        cam.x=from.x+(x-from.x)*t; cam.y=from.y+(y-from.y)*t;
        cam.s=from.s+(s-from.s)*t; clampCam();
        if(t>=1){anim=null; scheduleAuto();} }}; loop(); }

    /* ---------- gravity focus (a focused file becomes a mass) ---------- */
    let focus=-1, focusAuto=false, savedPos=null, grav=null, pulse=null;
    // the saved set an in-flight focus RELEASE is still easing toward —
    // stays set until that animation's last frame, so an interruption
    // mid-return can still snap the nodes to where the return was headed
    let focusHome=null;
    function setFocus(i, auto){
      if(focus===i){ focusAuto = focusAuto && !!auto; return; }
      // a standing gather must be home BEFORE this function reads N[j]
      // below, or its own savedPos snapshot freezes in the SPIRAL
      // position rather than the settled one a later release must land
      // on — and a standing (or still-returning) focus the same way,
      // or a refocus snapshots another orbit's mid-flight positions
      hardReleaseGather();
      hardReleaseFocus();
      focus=i; focusAuto=!!auto; savedPos={};
      const n=N[i], targets={};
      const span=Math.min(vw,vh)/cam.s;      // orbit sized to what is visible
      conn[i].forEach(e=>{ const j=(e.s===i? e.t : e.s), q=N[j];
        savedPos[j]={x:q.x,y:q.y};
        const dx=q.x-n.x, dy=q.y-n.y, d=Math.sqrt(dx*dx+dy*dy)||1;
        let want = Math.min(240, span*(0.16 + 0.24/(1+Math.log(1+e.w))));
        want = Math.max(30, want);
        targets[j]={x:n.x+dx/d*want, y:n.y+dy/d*want}; });
      if(reduced){ for(const j in targets){N[j].x=targets[j].x; N[j].y=targets[j].y;} requestDraw(); }
      else { const t0=performance.now();
        grav={step(now){ let t=Math.min(1,(now-t0)/450); t=1-Math.pow(1-t,3);
          for(const j in targets){ const s=savedPos[j], g=targets[j];
            N[j].x=s.x+(g.x-s.x)*t; N[j].y=s.y+(g.y-s.y)*t; }
          if(t>=1) grav=null; }}; loop(); }
      showCard(i);
      if(typeof self.onFileSelect==="function") self.onFileSelect(N[i].id);
    }
    function releaseFocus(silent){
      if(focus<0){return;}
      const sp=savedPos; savedPos=null; const cur={};
      for(const j in sp) cur[j]={x:N[j].x,y:N[j].y};
      focus=-1; focusAuto=false; hideCard();
      if(reduced||silent){ for(const j in sp){N[j].x=sp[j].x; N[j].y=sp[j].y;} requestDraw(); return; }
      focusHome=sp;   // findable until the return below lands, so an
                      // interruption can hard-snap to the same homes
      const t0=performance.now();
      grav={step(now){ let t=Math.min(1,(now-t0)/380); t=1-Math.pow(1-t,3);
        for(const j in sp){ N[j].x=cur[j].x+(sp[j].x-cur[j].x)*t;
          N[j].y=cur[j].y+(sp[j].y-cur[j].y)*t; }
        if(t>=1){ grav=null; focusHome=null; } }}; loop();
    }
    /* Snaps whatever the focus mechanic is holding straight home, with
       no easing and no animation frame: a STANDING focus (its orbit's
       saved positions) or an in-flight focus RETURN (the homes it was
       still easing toward), clearing the focus state and its card
       either way. The mirror of hardReleaseGather, called by anything
       about to take its own position snapshot — gather(), or setFocus()
       replacing one focus with another — so no snapshot ever freezes an
       orbit or a mid-return position as a node's home. */
    function hardReleaseFocus(){
      if(focus>=0){
        grav=null;               // stop the orbit easing before its saved set goes away
        const sp=savedPos; savedPos=null;
        focus=-1; focusAuto=false; hideCard();
        for(const j in sp){ N[j].x=sp[j].x; N[j].y=sp[j].y; }
        requestDraw(); return;
      }
      if(focusHome){
        grav=null;               // stop the return easing; we land it ourselves
        const sp=focusHome; focusHome=null;
        for(const j in sp){ N[j].x=sp[j].x; N[j].y=sp[j].y; }
        requestDraw();
      }
    }
    // the corner the card currently occupies ('tl'/'tr'/'bl'/'br'), or
    // null when no focus has placed it yet — cleared on every fresh
    // focus so a newly opened card always starts from its own farthest
    // corner, and held between frames of the SAME focus so it does not
    // flap between two corners as the node crosses the stage's midline
    let cardCorner=null;
    function showCard(i){ const n=N[i];
      cardN.textContent=n.id;
      cardM.textContent=n.in+" inbound · "+countNoun(n.d, "link", "links")+" · "+
        countNoun(n.sy, "symbol", "symbols")+" · "+n.f+"/";
      card.style.display="block"; cardCorner=null; positionCard(i); }
    /* The stage's own live furniture, as obstacle rects in stage
       coordinates (the same canvas-relative frame toScreen produces) —
       measured fresh on every call since a corner pick is rare (once
       per focus, or on a 120px re-pick) and the DOM can have resized
       or the key panel opened since the last one. .wm-key is included
       only while shown: hidden, it would otherwise still claim its
       laid-out corner even though nothing is actually drawn there. */
    function furnitureRects(){
      const cr=cv.getBoundingClientRect();
      function rectOf(el){ const r=el.getBoundingClientRect();
        return {left:r.left-cr.left, top:r.top-cr.top,
                right:r.right-cr.left, bottom:r.bottom-cr.top}; }
      const out=[".wm-level",".wm-hint",".wm-zoomctl",".wm-keybtn"]
        .map(sel=>container.querySelector(sel)).filter(Boolean).map(rectOf);
      if(!keyEl.hidden) out.push(rectOf(keyEl));
      return out;
    }
    /* Whatever extra obstacle rects the caller has registered through
       cardObstacles (see PUBLIC SURFACE), called fresh at the same
       pick points as furnitureRects — wrapped so a missing provider
       (the default) or one that throws or returns something other
       than an array simply adds no obstacles, rather than ever
       breaking the card. */
    function callerObstacles(){
      if(typeof self.cardObstacles !== "function") return [];
      try{ const out=self.cardObstacles(); return Array.isArray(out)?out:[]; }
      catch(e){ return []; }
    }
    function rectOverlapArea(a,b){
      const w=Math.max(0, Math.min(a.right,b.right)-Math.max(a.left,b.left));
      const h=Math.max(0, Math.min(a.bottom,b.bottom)-Math.max(a.top,b.top));
      return w*h;
    }
    /* Places the card at whichever stage corner overlaps LEAST with the
       obstacle rects — the stage's own furniture plus whatever the
       caller has registered — inset a fixed 12px from that corner's
       own two edges. Ties, including the common all-obstacle-clear
       tie, break toward the corner farthest from the focused node's
       own screen point.
       Steps: measure the card's own rendered size (it is already
       display:block with its real text by the time this runs) and
       build each corner's own candidate rect; on the first call for
       this focus (cardCorner still null) score every corner and pick
       the least-overlap one; on every later call for the SAME focus —
       this runs once per drawn frame while a focus stands — keep the
       current corner unless the node has drifted within 120px of the
       card's own rect, only then re-scoring and re-picking, which is
       what stops the card flapping between two corners as the node
       crosses the stage's midline. */
    function positionCard(i){ if(focus<0)return; const p=toScreen(N[i].x,N[i].y);
      // corner placement is OPT-IN: only a caller that registered a
      // cardObstacles provider gets it. With no provider the card keeps
      // its default small offset beside the focused node, clamped at
      // the viewport edges — so a screen that never opted in keeps the
      // card beside the node it describes
      if(typeof self.cardObstacles !== "function"){
        card.style.left=Math.min(vw-300,Math.max(8,p.x+18))+"px";
        card.style.top=Math.min(vh-70,Math.max(8,p.y-14))+"px"; keepCardOffPanels(p); return; }
      const cw=card.offsetWidth, ch=card.offsetHeight, inset=12;
      const rects={tl:{left:inset,top:inset,right:inset+cw,bottom:inset+ch},
                   tr:{left:vw-cw-inset,top:inset,right:vw-inset,bottom:inset+ch},
                   bl:{left:inset,top:vh-ch-inset,right:inset+cw,bottom:vh-inset},
                   br:{left:vw-cw-inset,top:vh-ch-inset,right:vw-inset,bottom:vh-inset}};
      // the stage's own four corners — distance to THESE, not to the
      // card's rect, is what the farthest-from-node tiebreak measures
      const anchors={tl:{x:0,y:0}, tr:{x:vw,y:0}, bl:{x:0,y:vh}, br:{x:vw,y:vh}};
      function bestCorner(){
        const obstacles=furnitureRects().concat(callerObstacles());
        let best="tl", bestScore=Infinity, bestDist=-1;
        for(const k in rects){ const r=rects[k];
          let score=0; obstacles.forEach(o=>{ score+=rectOverlapArea(r,o); });
          const a=anchors[k], d=Math.hypot(p.x-a.x,p.y-a.y);
          if(score<bestScore || (score===bestScore && d>bestDist)){
            best=k; bestScore=score; bestDist=d; } }
        return best;
      }
      if(!cardCorner) cardCorner=bestCorner();
      else { const r=rects[cardCorner];
        const dx=Math.max(r.left-p.x, 0, p.x-r.right), dy=Math.max(r.top-p.y, 0, p.y-r.bottom);
        if(Math.hypot(dx,dy) < 120) cardCorner=bestCorner(); }
      const c=rects[cardCorner];
      card.style.left=c.left+"px"; card.style.top=c.top+"px"; keepCardOffPanels(p); }
    function hideCard(){ card.style.display="none"; cardCorner=null; }
    // the rectangles, in stage pixels, of the panels the last frame painted
    // for the files open at the FUNCTIONS level; the focus card keeps off them
    let openPanels=[];
    /* Keeps the focus card off every open file's panel: when the place the
       card was given overlaps one, it moves to the first of a few places
       that overlap none -- above the focused dot on its right, then on its
       left, then beside the panel on its right, then on its left -- each
       kept inside the stage; when none is clear the card is hidden while the
       panel stays open, the panel's head naming the file the card would.
       @param p: the focused node's screen point, {x, y} (object) */
    function keepCardOffPanels(p){
      card.style.visibility="";
      if(!openPanels.length) return;
      const cw=card.offsetWidth, ch=card.offsetHeight;
      // the card's rectangle with its top left corner at a point, kept inside the stage
      const placed=(left,top)=>{ const l=Math.min(Math.max(8,left), vw-cw-8), t=Math.min(Math.max(8,top), vh-ch-8);
        return {left:l, top:t, right:l+cw, bottom:t+ch}; };
      const clear=r=>openPanels.every(panel=>!rectOverlapArea(r, panel));
      if(clear(placed(parseFloat(card.style.left), parseFloat(card.style.top)))) return;
      const panel=openPanels[0];
      const spot=[placed(p.x+18, p.y-ch-10), placed(p.x-18-cw, p.y-ch-10),
        placed(panel.right+12, panel.top), placed(panel.left-cw-12, panel.top)].find(clear);
      if(spot){ card.style.left=spot.left+"px"; card.style.top=spot.top+"px"; }
      else card.style.visibility="hidden";
    }

    /* ---------- auto-gravity: dive deep onto a file = it becomes the mass ---------- */
    let autoT=null;
    function scheduleAuto(){ clearTimeout(autoT); autoT=setTimeout(checkAuto, 300); }
    function checkAuto(){
      // a camera FLIGHT in progress means the view is in transit, not a
      // place the user is looking at: judging mid-flight would release a
      // focus as "flown away from" and adopt whatever passes the centre
      // on the way, so the check waits and judges on arrival instead
      // (the flight's own landing also schedules a check of its own)
      if(anim){ scheduleAuto(); return; }
      const z=cam.s/fitScale;
      if(z<7){ if(focus>=0&&focusAuto) releaseFocus(); return; }
      if(focus>=0){
        const p=toScreen(N[focus].x,N[focus].y);
        if(Math.hypot(p.x-vw/2,p.y-vh/2) < Math.min(vw,vh)*0.5) return;
        releaseFocus(); }  // any mass you fly away from lets go — manual or auto
      let best=-1,bd=1e9;
      N.forEach((n,i)=>{ if(n.d===0)return; const p=toScreen(n.x,n.y);
        if(p.x<-60||p.x>vw+60||p.y<-60||p.y>vh+60)return;
        const d=Math.hypot(p.x-vw/2,p.y-vh/2); if(d<bd){bd=d;best=i;} });
      if(best>=0 && bd < Math.min(vw,vh)*0.42) setFocus(best,true);
    }

    /* ---------- gather: a caller-named set of nodes pulled onto a spiral
       around one point, and released back again ---------- */
    // the node indices the standing gather owns (empty when none stands)
    // and each one's own position from just before that gather started —
    // release eases every one of them back to exactly this. Both stay
    // set for as long as ANY animation (onto the spiral or home again)
    // is moving these nodes, so an interruption can always find them.
    let gatheredIdx=null, gatheredSaved=null, gatherAnim=null;
    /* The node index for a file id, or -1 when the map carries no such
       file — a caller may name a file the map never drew. */
    function indexOfId(id){ return N.findIndex(n=>n.id===id); }
    /* Snaps whatever gather currently stands straight back to its own
       saved position, with no easing and no animation frame, and clears
       the standing state. Called by anything about to replace or absorb
       a standing gather — a new gather() call, or setFocus() taking its
       own position snapshot — so the set being displaced is never
       abandoned mid-flight, as simply overwriting gatherAnim would leave
       it: the node's OWN release home is always the destination, whether
       that release ever gets to ease there or is short-circuited here. */
    function hardReleaseGather(){
      if(!gatheredIdx) return;
      const idx=gatheredIdx, saved=gatheredSaved;
      gatheredIdx=null; gatheredSaved=null; gatherAnim=null;
      idx.forEach(i=>{ N[i].x=saved[i].x; N[i].y=saved[i].y; });
    }
    /* Moves the named files' own nodes onto a spiral around point, eased
       the same way a focused file's own connections ease into orbit.
       Steps: hard-release whatever gather already stands, since only
       one may stand at a time and its own eased release would otherwise
       be overwritten before a single frame of it ever ran; resolve
       every name to a node index, dropping any the map does not carry;
       clamp the spiral's own centre to a screen point safely inside the
       stage (so an anchor pinned near an edge is not itself off-stage),
       and cap the radius so a disc of that size around the clamped
       centre still fits the stage's margin — every ring lands on
       screen, however many files are named; remember each one's own
       position so release can restore it; place node k of the spiral at
       radius min(14*sqrt(k), the stage cap) and angle 2.4 rad from
       point — a close approximation of the golden angle (2.39996 rad),
       the constant every even point-packing spiral turns by — a Fermat
       spiral, whose square-root radius keeps a caller naming hundreds
       of files from being flung thousands of units out, unlike a radius
       that grew by a fixed 14 on every single node; ease every named
       node from its own remembered position to its own spiral point over
       one motion, then leave it frozen there exactly like every other
       settled node. */
    function gather(fileIds, point){
      hardReleaseGather();
      // the focus mirror of the line above: a standing focus (or its
      // in-flight return) must be home before saved{} reads N[i] below,
      // or this gather saves ORBIT positions as the homes release
      // restores — the same snapshot corruption in the other direction
      hardReleaseFocus();
      const idx=(fileIds||[]).map(indexOfId).filter(i=>i>=0);
      if(!idx.length) return;
      const margin=26;
      const rawScreen=toScreen(point.x, point.y);
      // clamp the spiral's own centre into the stage first, so every
      // radius measured from it below is measured from an on-stage point
      const cx=Math.min(Math.max(rawScreen.x, margin), Math.max(margin, vw-margin));
      const cy=Math.min(Math.max(rawScreen.y, margin), Math.max(margin, vh-margin));
      // the largest disc, centred there, that still clears every edge
      const maxScreenR=Math.max(12, Math.min(cx-margin, vw-margin-cx,
                                              cy-margin, vh-margin-cy));
      const centre=toWorld(cx, cy);
      const worldCap=maxScreenR/cam.s;
      const saved={}, targets={};
      idx.forEach((i,k)=>{
        saved[i]={x:N[i].x,y:N[i].y};
        const radius=Math.min(14*Math.sqrt(k), worldCap), angle=2.4*k;
        targets[i]={x:centre.x+Math.cos(angle)*radius, y:centre.y+Math.sin(angle)*radius};
      });
      gatheredIdx=idx; gatheredSaved=saved;
      if(reduced){ idx.forEach(i=>{ N[i].x=targets[i].x; N[i].y=targets[i].y; }); requestDraw(); return; }
      const t0=performance.now();
      gatherAnim={step(now){ let t=Math.min(1,(now-t0)/450); t=1-Math.pow(1-t,3);
        idx.forEach(i=>{ const s=saved[i], g=targets[i];
          N[i].x=s.x+(g.x-s.x)*t; N[i].y=s.y+(g.y-s.y)*t; });
        if(t>=1) gatherAnim=null; }}; loop();
    }
    /* Eases every gathered node back to the position gather recorded for
       it, over one motion, then clears the standing gather so a later
       call finds none to release. Does nothing when no gather stands.
       gatheredIdx/gatheredSaved stay set until this animation's own
       last frame, so an interruption mid-release still finds them and
       can hard-release to the same destination this was already easing
       toward. */
    function release(){
      if(!gatheredIdx) return;
      const idx=gatheredIdx, saved=gatheredSaved;
      const cur={};
      idx.forEach(i=>{ cur[i]={x:N[i].x,y:N[i].y}; });
      if(reduced){ idx.forEach(i=>{ N[i].x=saved[i].x; N[i].y=saved[i].y; });
        gatheredIdx=null; gatheredSaved=null; gatherAnim=null; requestDraw(); return; }
      const t0=performance.now();
      gatherAnim={step(now){ let t=Math.min(1,(now-t0)/450); t=1-Math.pow(1-t,3);
        idx.forEach(i=>{ const c=cur[i], s=saved[i];
          N[i].x=c.x+(s.x-c.x)*t; N[i].y=c.y+(s.y-c.y)*t; });
        if(t>=1){ gatherAnim=null; gatheredIdx=null; gatheredSaved=null; } }}; loop();
    }

    /* ---------- tracing + filter ---------- */
    let traced=null;
    const filter={minDeg:1, orphan:"show", inc:true, call:true};
    function nodePasses(n){ return n.d===0 ? filter.orphan!=="hide"
                                           : n.d>=filter.minDeg; }
    function nodeAlphaCap(n){ return n.d===0
      ? (filter.orphan==="dim"?0.15:0.45)
      : (n.d>=filter.minDeg?1:0.08); }

    /* ---------- the floor: past FILES, one file opens into its functions ---------- */
    // the floor's one sentence for a file it opens onto no function: true of a
    // file that defines nothing and of a file of data classes alone
    const NO_FUNCTIONS = "The scan read no functions in this file.";
    // the sentence for a file whose function rows carry a cross-file call lane
    // and no in-file count: the run does not count calls inside its language's
    // files
    const NOT_COUNTED = "The scan does not trace calls between the functions of this file.";
    // the sentence for the measured zero: a file whose function rows carry the
    // in-file count, every function traced, no call recorded between any two
    // of them and no line drawn
    const NO_CALL_RECORDED = "The scan recorded no call between these functions.";
    // the same measured zero over a file of one function, where there is no
    // "between" to speak of
    const NO_CALL_RECORDED_ONE = "The scan recorded no call to this function from inside this file.";
    // the most calling files the note of calls from other files names; the
    // files past them are counted
    const INBOUND_FILES_NAMED = 3;
    // the row kinds the payload names callable: the only rows the floor draws
    // as boxes, and the only rows whose call fields speak about its lines
    const callableKinds = new Set((data.kinds && data.kinds.callable) || []);
    // the Inside view whose floor model every entry is built from, made on first use
    let insideView = null;
    // each file's entry by node index, built once: the payload never changes
    const floorByIndex = new Map();
    /* The mark a function's box carries when the floor draws none of the
       calls to it: for a row the scan did not trace, the Inside view badge's
       own word for it ("too short", "not traced" or "ambiguous"), else, for
       a definition whose name another row speaks for, that row's line: the
       box the calls the scan resolved into that name are drawn on.
       @param m: one node of a floor model (object)
       @return: the mark, or null when the box carries none (string or null) */
    function floorMark(m){
      if(!m.traced) return m.untracedWord;
      return m.sameNameOf ? "same name as line "+m.sameNameOf : null;
    }
    /* A list of phrases as one run of English: "a", "a or b", "a, b or c".
       @param items: the phrases, in order; at least one (array of string)
       @param word: the word before the last phrase, "and" or "or" (string)
       @return: the joined phrases (string) */
    function listWords(items, word){
      return items.length>1
        ? items.slice(0,-1).join(", ")+" "+word+" "+items[items.length-1] : items[0];
    }
    /* A scanned name as the floor paints it among its own words: wrapped in
       a first-strong isolate (U+2068 ... U+2069), so a direction control
       inside the name reorders the name alone, never the words around it.
       @param text: the scanned name (string)
       @return: the name inside its isolate (string) */
    function isolate(text){ return "\u2068"+text+"\u2069"; }
    /* The note for the calls other files make into this file's functions,
       or null when the scan recorded none: the total, then each calling file
       by its label with its calls, most calls first and a tie in label
       order, the files past the first few counted.
       @param rows: the file's callable rows, each with the `callers` pairs
         [file index, call sites] the scan recorded for it (array)
       @param boxes: how many functions the floor shows (number)
       @return: the note, e.g. The scan recorded 3 calls into these functions
         from other files: 2 from counter.py and 1 from menu.py. (string or
         null) */
    function inboundNote(rows, boxes){
      // each calling file's call sites, over every function row
      const sitesByFile=new Map();
      rows.forEach(row=>(row.callers||[]).forEach(pair=>
        sitesByFile.set(pair[0], (sitesByFile.get(pair[0])||0)+pair[1])));
      if(!sitesByFile.size) return null;
      // the calling files by label, most calls first, a tie in label order
      const files=[...sitesByFile].map(([fileIdx,calls])=>({label:N[fileIdx].label||N[fileIdx].id, calls}))
        .sort((a,b)=>b.calls-a.calls || (a.label<b.label ? -1 : a.label>b.label ? 1 : 0));
      const total=files.reduce((sum,file)=>sum+file.calls, 0);
      const parts=files.slice(0,INBOUND_FILES_NAMED).map(file=>file.calls+" from "+isolate(file.label));
      const rest=files.length-INBOUND_FILES_NAMED;
      if(rest>0) parts.push("+"+countNoun(rest, "more file", "more files"));
      return "The scan recorded "+countNoun(total, "call", "calls")+" into "+
        countWord(boxes, "this function", "these functions")+" from "+
        countWord(files.length, "another file", "other files")+": "+listWords(parts, "and")+".";
    }
    /* The note under a floor holding a function whose calls the scan did
       not trace, naming each such mark the floor shows.
       @param words: the distinct marks of the untraced boxes, in box order
         (array of string)
       @return: the note, e.g. The scan did not trace the calls to a function
         marked “ambiguous” or “too short”. (string) */
    function notTracedNote(words){
      return "The scan did not trace the calls to a function marked "+
        listWords(words.map(word=>"“"+word+"”"), "or")+".";
    }
    /* The note for the in-file calls the scan recorded that the floor draws
       no solid line for, counted by where they come from, or null when every
       recorded in-file call has its line.
       @param undrawn: the floor model's call sites with no line, {module,
         sameName, noBox} (object)
       @return: the note, e.g. No solid line is drawn for 3 calls the scan
         recorded inside this file: 1 from module-level code and 2 from a
         name this file defines more than once. (string or null) */
    function undrawnNote(undrawn){
      const total=undrawn.module+undrawn.sameName+undrawn.noBox;
      if(!total) return null;
      const parts=[];
      if(undrawn.module) parts.push(undrawn.module+" from module-level code");
      if(undrawn.sameName) parts.push(undrawn.sameName+" from a name this file defines more than once");
      if(undrawn.noBox) parts.push(undrawn.noBox+" from a caller that has no box here");
      return "No solid line is drawn for "+countNoun(total, "call", "calls")+
        " the scan recorded inside this file: "+listWords(parts, "and")+".";
    }
    /* The note for the calls the scan recorded in this file to a name the
       file defines more than once, or null when there are none: no line can
       end on one of those definitions, so the calls are counted instead. A
       bare call reaches one of the definitions and the scan cannot tell
       which; a call written on an object is tied to this file by its name
       alone, so it is said to be matched by name only, never to reach one.
       Steps: the total, then the reason, which names each kind present.
       @param calls: the bare call sites, from the floor model's
         `undrawn.toSameName` (number)
       @param onObject: the call sites written on an object, from
         `undrawn.toSameNameOnObject` (number)
       @return: the note, e.g. No line is drawn for 2 calls the scan recorded
         in this file to a name the file defines more than once, since the
         scan cannot tell which definition each one reaches. (string or
         null) */
    function sharedNameNote(calls, onObject){
      const total=calls+onObject;
      if(!total) return null;
      const head="No line is drawn for "+countNoun(total, "call", "calls")+
        " the scan recorded in this file to a name the file defines more than once";
      // why the bare calls draw no line: one of several definitions, unknown which
      const unknownWhich="the scan cannot tell which definition "+countWord(calls, "it reaches", "each one reaches");
      if(!onObject) return head+", since "+unknownWhich+".";
      if(!calls) return head+", since a call written on an object is matched by name only.";
      return head+": for "+calls+" "+unknownWhich+", and "+onObject+
        ", written on an object, "+countWord(onObject, "is", "are")+" matched by name only.";
    }
    /* The note for the function bodies whose calls the scan read but could
       not tie to exactly one definition of this file (`shapes_refused`,
       counted by cause), or null when it refused none or the node carries no
       count: a refused body's calls start no dashed line and credit no stub.
       @param refused: the node's refusal counts by cause, or undefined
         (object or undefined)
       @return: the note, e.g. The scan could not match 2 function bodies in
         this file to exactly one definition, so the calls written in them
         add no dashed line and no stub line here. (string or null) */
    function refusedNote(refused){
      // the refusals of every cause together
      const total=Object.values(refused||{}).filter(Number.isFinite).reduce((a,b)=>a+b, 0);
      if(!total) return null;
      return "The scan could not match "+countNoun(total, "function body", "function bodies")+
        " in this file to exactly one definition, so the calls written in "+
        countWord(total, "it", "them")+" add no dashed line and no stub line here.";
    }
    /* One file's floor entry, built once and kept, or null when this page
       cannot build one: InsideView is not served here, or the node carries
       no function rows.
       Steps: build the Inside view on first use; take its floor model of
       this file's own rows and mark each node; choose the sentence the floor
       shows -- the no-functions sentence when no function opened, else the
       file's own fn_note when the payload carries one, else the not-counted
       sentence when a function row carries the cross-file lane and none the
       in-file count (a class row's callers are the class being built, which
       says nothing about calls between functions), else the measured-zero
       sentence when the in-file count was taken over every function shown
       and recorded no call between them, no shape writes a call to a name
       the file defines more than once and the floor draws no line (said of
       the one function when it shows one), else none; add, to the notes
       under it, the note counting the calls other files make into these
       functions, the note counting the recorded in-file calls no solid
       line stands for, the note counting the calls to a name the file
       defines more than once, the note counting the function bodies the scan could
       not match to one definition, then the note naming each
       mark of a node whose calls were not traced; name each stub's callee
       file by the label the payload gives it, or by its id where the node
       carries no label.
       @param i: the file's index into data.nodes (number)
       @return: {index, id, nodes, edges, stubs, sentence, notes}, or null --
         `notes` the sentences shown under the sentence, in order (object or
         null) */
    function floorFor(i){
      if(floorByIndex.has(i)) return floorByIndex.get(i);
      const n=N[i];
      let entry=null;
      if(Array.isArray(n.fns) && typeof InsideView==="function"){
        if(!insideView) insideView=new InsideView(data);
        const model=insideView.floorModel(n,i);
        const nodes=model.nodes.map(m=>Object.assign({}, m, {mark:floorMark(m)}));
        // `callers` is the cross-file lane, `inside` the in-file count, each
        // read on the function rows alone
        const fnRows=n.fns.filter(r=>callableKinds.has(r.kind));
        const counted=fnRows.some(r=>"inside" in r);
        const uncounted=fnRows.some(r=>"callers" in r) && !counted;
        // counted, every box traced, no recorded in-file call, no call
        // written to a name defined more than once and no line: a zero the
        // scan measured over every function shown
        const noneRecorded=counted && nodes.every(m=>m.traced) && !model.edges.length &&
          !model.undrawn.toSameName && !model.undrawn.toSameNameOnObject &&
          !fnRows.some(r=>r.inside && r.inside.by && r.inside.by.length);
        // each distinct mark of an untraced box, in the order the boxes stand
        const untracedWords=[...new Set(nodes.filter(m=>!m.traced).map(m=>m.mark))];
        const notes=[inboundNote(fnRows, nodes.length), undrawnNote(model.undrawn),
          sharedNameNote(model.undrawn.toSameName, model.undrawn.toSameNameOnObject),
          refusedNote(n.shapes_refused)].filter(Boolean);
        if(untracedWords.length) notes.push(notTracedNote(untracedWords));
        // the measured zero, said of the one function where there is only one
        const zero=countWord(nodes.length, NO_CALL_RECORDED_ONE, NO_CALL_RECORDED);
        entry={index:i, id:n.id, nodes, edges:model.edges,
          stubs:model.stubs.map(st=>Object.assign({}, st, {label:N[st.fileIdx].label||st.file})),
          sentence: !nodes.length ? NO_FUNCTIONS : n.fn_note ||
            (uncounted ? NOT_COUNTED : noneRecorded ? zero : null),
          notes};
      }
      floorByIndex.set(i,entry);
      return entry;
    }
    /* The floor entries open now: none below the FUNCTIONS level; at it, the
       entry of the one file nearest the stage centre among the files the
       filter shows, when that file lies within the reach the auto-focus
       judges by (0.42 of the stage's shorter side).
       @return: the open entries, from floorFor; empty or one (array) */
    function floorEntries(){
      if(levelName()!=="FUNCTIONS") return [];
      let best=-1, bd=1e9;
      N.forEach((n,i)=>{ if(!nodePasses(n))return; const p=toScreen(n.x,n.y);
        const d=Math.hypot(p.x-vw/2,p.y-vh/2); if(d<bd){bd=d;best=i;} });
      if(best<0 || bd>=Math.min(vw,vh)*0.42) return [];
      const entry=floorFor(best);
      return entry ? [entry] : [];
    }
    /* One floor entry as the probe reports it: each node by name, line, kind
       and mark, each call by the names at its two ends, each stub by the
       name it starts from (null where no one function is credited with it),
       its callee file's id and its sites, then the sentence and the notes
       the frame paints under it, the counted notes of what has no room on
       the stage among them.
       @param entry: one entry from floorFor (object)
       @return: {id, nodes: [{name, line, kind, mark}], edges: [{from, to,
         dashed}], stubs: [{from, file, sites, dashed}], sentence, notes}
         (object) */
    function floorReading(entry){
      const nameOf=new Map(entry.nodes.map(m=>[m.id,m.name]));
      return {id:entry.id,
        nodes:entry.nodes.map(m=>({name:m.name, line:m.line, kind:m.kind, mark:m.mark})),
        edges:entry.edges.map(e=>({from:nameOf.get(e.s), to:nameOf.get(e.t), dashed:e.dashed})),
        stubs:entry.stubs.map(st=>({from:st.s ? nameOf.get(st.s) : null, file:st.file,
          sites:st.sites, dashed:st.dashed})),
        sentence:entry.sentence, notes:floorLayout(entry).notes};
    }
    /* Traces a rounded rectangle as the canvas's current path.
       @param x, y: the top-left corner, in screen pixels (number)
       @param w, h: the width and height, in screen pixels (number)
       @param r: the corner radius, in screen pixels (number) */
    function roundRectPath(x,y,w,h,r){
      ctx.beginPath(); ctx.moveTo(x+r,y);
      ctx.arcTo(x+w,y,x+w,y+h,r); ctx.arcTo(x+w,y+h,x,y+h,r);
      ctx.arcTo(x,y+h,x,y,r); ctx.arcTo(x,y,x+w,y,r); ctx.closePath();
    }
    /* The text cut to fit max pixels in the canvas's current font.
       @param text: the text to fit (string)
       @param max: the widest it may draw, in pixels (number)
       @return: the text, or its longest head that fits followed by "…" (string) */
    function fitText(text, max){
      if(ctx.measureText(text).width<=max) return text;
      let s=text;
      while(s.length>1 && ctx.measureText(s+"…").width>max) s=s.slice(0,-1);
      return s+"…";
    }
    /* A path cut from its start to fit max pixels in the canvas's current
       font, so its end, the file's own name, always shows: the longest tail
       that starts at a "/" and fits after a "…", else the longest tail of
       the last name that does.
       @param path: the path to fit (string)
       @param max: the widest it may draw, in pixels (number)
       @return: the path, or "…" and its longest tail that fits (string) */
    function fitStart(path, max){
      if(ctx.measureText(path).width<=max) return path;
      // each tail that opens at a folder boundary, the longest first
      for(let k=path.indexOf("/"); k>=0; k=path.indexOf("/", k+1)){
        if(ctx.measureText("…"+path.slice(k)).width<=max) return "…"+path.slice(k);
      }
      let tail=path.slice(path.lastIndexOf("/")+1);
      while(tail.length>1 && ctx.measureText("…"+tail).width>max) tail=tail.slice(1);
      return "…"+tail;
    }
    /* The text cut in its middle to fit max pixels in the canvas's current
       font, so its start and its end both show: two long names that share
       their start still paint apart by their ends.
       @param text: the text to fit (string)
       @param max: the widest it may draw, in pixels (number)
       @return: the text, or its longest head and tail of near equal length
         that fit around a "…" between them (string) */
    function fitMiddle(text, max){
      if(ctx.measureText(text).width<=max) return text;
      // the characters kept, split between the head and the tail
      let kept=text.length-1;
      const cut=k=>text.slice(0,Math.ceil(k/2))+"…"+text.slice(text.length-Math.floor(k/2));
      while(kept>1 && ctx.measureText(cut(kept)).width>max) kept--;
      return cut(kept);
    }
    /* The text broken at spaces into rows no wider than max pixels in the
       current font; a single word wider than max keeps a row of its own.
       @param text: the text to wrap (string)
       @param max: the widest a row may draw, in pixels (number)
       @return: the rows, in order (array of string) */
    function wrapText(text, max){
      const rows=[]; let row="";
      text.split(/\s+/).forEach(word=>{ const next=row ? row+" "+word : word;
        if(row && ctx.measureText(next).width>max){ rows.push(row); row=word; }
        else row=next; });
      if(row) rows.push(row);
      return rows;
    }
    /* How far one line keeps from the others that share a gap or a box
       edge: lines are numbered as they are routed, and five neighbours in
       that order stand at five different offsets, so two lines running the
       same gap or leaving the same box rarely lie on one another.
       @param lane: the line's number (number)
       @return: {gap, edge} -- the offset across a gap and along a box's
         edge, in screen pixels (object) */
    function laneOffsets(lane){
      const spread=lane%5-2;
      return {gap:spread*4, edge:spread*10};
    }
    /* The middle of the gap below row r of a floor's grid, where lines run
       across the grid between its rows.
       @param grid: the grid, from floorLayout (object)
       @param r: the row (number)
       @return: its y, in screen pixels (number) */
    function rowGapY(grid, r){ return grid.top+r*(grid.boxH+grid.gapY)+grid.boxH+grid.gapY/2; }
    /* The middle of the gap to the left of column c of a floor's grid, where
       lines run down the grid between its columns; c equal to the column
       count is the gap after the last column.
       @param grid: the grid, from floorLayout (object)
       @param c: the column (number)
       @return: its x, in screen pixels (number) */
    function colGapX(grid, c){ return grid.left+c*(grid.boxW+grid.gapX)-grid.gapX/2; }
    /* The points a call line takes from box a to box b so that it crosses
       no box: a loop on a's right side for a box calling itself; a straight
       line between the facing edges of two boxes side by side in one row;
       otherwise down from a's bottom into the gap below a's row, along it,
       and, when b is entered from another row's gap, down the gap between
       columns beside b's column, along b's row gap, and into b's top (b
       stands lower) or its bottom (b stands level or higher).
       @param grid: the grid, from floorLayout (object)
       @param a, b: the caller's and the callee's boxes, {x, y, w, h, row,
         col} (object)
       @param lane: the line's number, from laneOffsets (number)
       @return: the line's points in order, [x, y] each, the last on b's
         border (array) */
    function callRoute(grid, a, b, lane){
      const off=laneOffsets(lane);
      if(a===b){ const right=a.x+a.w, mid=a.y+a.h/2;
        return [[right,mid-6],[right+9,mid-6],[right+9,mid+6],[right,mid+6]]; }
      if(a.row===b.row && Math.abs(a.col-b.col)===1){
        const across=a.y+a.h/2+off.gap;
        return a.col<b.col ? [[a.x+a.w,across],[b.x,across]] : [[a.x,across],[b.x+b.w,across]]; }
      const fromX=a.x+a.w/2+off.edge, toX=b.x+b.w/2+off.edge;
      const lower=b.row>a.row;
      // the row whose gap b is entered from: the one above b when b stands lower
      const entryRow=lower ? b.row-1 : b.row;
      const leaveY=rowGapY(grid, a.row)+off.gap, enterY=rowGapY(grid, entryRow)+off.gap;
      const points=[[fromX,a.y+a.h],[fromX,leaveY]];
      if(entryRow!==a.row){
        // the column gap beside b on a's side of it, or beside b in its own column
        const gap=b.col>a.col ? b.col : b.col<a.col ? b.col+1 : (b.col>0 ? b.col : 1);
        const downX=colGapX(grid, gap)+off.gap;
        points.push([downX,leaveY],[downX,enterY]);
      }
      points.push([toX,enterY],[toX, lower ? b.y : b.y+b.h]);
      return points;
    }
    /* The points a stub line takes from box a to its stub so that it
       crosses no box: straight across when a stands in the last column
       level with the stub; otherwise down from a's bottom into the gap below
       a's row, along it to the lane between the grid and the stub column,
       down that lane to the stub's middle and into its left edge.
       @param grid: the grid, from floorLayout (object)
       @param a: the credited function's box, {x, y, w, h, row, col} (object)
       @param stub: the stub's box, {x, y, w, h} (object)
       @param lane: the line's number, from laneOffsets (number)
       @return: the line's points in order, [x, y] each, the last on the
         stub's left edge (array) */
    function stubRoute(grid, a, stub, lane){
      const off=laneOffsets(lane);
      // the height a and the stub share, kept clear of their corners
      const shareTop=Math.max(a.y, stub.y)+4, shareBottom=Math.min(a.y+a.h, stub.y+stub.h)-4;
      if(a.col===grid.cols-1 && shareTop<=shareBottom){
        const across=(shareTop+shareBottom)/2;
        return [[a.x+a.w,across],[stub.x,across]]; }
      const fromX=a.x+a.w/2+off.edge, leaveY=rowGapY(grid, a.row)+off.gap;
      const laneX=grid.stubLane+off.gap, middle=stub.y+stub.h/2;
      return [[fromX,a.y+a.h],[fromX,leaveY],[laneX,leaveY],[laneX,middle],[stub.x,middle]];
    }
    /* Draws one line through its points: solid with an arrowhead at its
       last point for a resolved call; dashed, dimmer and headless for a call
       matched by name only, as the map draws its unproven edges. Leaves the
       line dash and the alpha set for the caller to reset.
       @param points: the line's points in order, [x, y] each (array)
       @param dashed: whether the call is matched by name only (bool) */
    function drawLine(points, dashed){
      ctx.globalAlpha=dashed ? 0.5 : 0.85;
      ctx.setLineDash(dashed ? [4,4] : []);
      ctx.beginPath(); ctx.moveTo(points[0][0], points[0][1]);
      points.slice(1).forEach(point=>ctx.lineTo(point[0], point[1]));
      ctx.stroke();
      if(dashed) return;
      // the arrowhead points along the line's last segment
      const [tx,ty]=points[points.length-1], [fx,fy]=points[points.length-2];
      const len=Math.hypot(tx-fx,ty-fy)||1, ux=(tx-fx)/len, uy=(ty-fy)/len, ah=7;
      ctx.beginPath(); ctx.moveTo(tx,ty);
      ctx.lineTo(tx-ux*ah-uy*ah*0.45, ty-uy*ah+ux*ah*0.45);
      ctx.lineTo(tx-ux*ah+uy*ah*0.45, ty-uy*ah-ux*ah*0.45);
      ctx.closePath(); ctx.fill();
    }
    // a box's inner margin, and where a function box's two lines stand, in
    // screen pixels from its left and top edges
    const BOX_PAD=8, NAME_Y=15, TAG_Y=29;
    /* Paints a floor box's fill and its border in the given colour, dashed
       when asked, and leaves the text colour set for the box's words.
       @param b: the box, {x, y, w, h} in screen pixels (object)
       @param col: the border's colour (string)
       @param dashed: whether the border is dashed (bool) */
    function boxFrame(b,col,dashed){
      ctx.fillStyle=PALETTE.boxBg; roundRectPath(b.x,b.y,b.w,b.h,5); ctx.fill();
      ctx.strokeStyle=col; ctx.lineWidth=1; ctx.setLineDash(dashed ? [3,3] : []); ctx.stroke();
      ctx.setLineDash([]); ctx.fillStyle=PALETTE.labelFg;
    }
    /* Paints one function's box in the canvas's current font: the name on
       its first line, given the box's whole width and cut in its middle when
       longer, and the dimmer line and mark on a second line of their own, so
       a mark never takes room from the name it marks.
       @param b: the box, {x, y, w, h} in screen pixels (object)
       @param col: the border's colour (string)
       @param dashed: whether the border is dashed (bool)
       @param name: the function's name (string)
       @param tag: its ":line" and mark (string) */
    function drawFunctionBox(b,col,dashed,name,tag){
      boxFrame(b,col,dashed);
      ctx.fillText(fitMiddle(name, b.w-2*BOX_PAD), b.x+BOX_PAD, b.y+NAME_Y);
      ctx.globalAlpha=0.6; ctx.fillText(fitText(tag, b.w-2*BOX_PAD), b.x+BOX_PAD, b.y+TAG_Y);
      ctx.globalAlpha=1;
    }
    /* Paints one stub's box in the canvas's current font: the callee file on
       its left, cut to the room the site count leaves, and the dimmer count
       on its right, on one line.
       @param b: the box, {x, y, w, h} in screen pixels (object)
       @param col: the border's colour (string)
       @param dashed: whether the border is dashed (bool)
       @param text: the callee file (string)
       @param tag: its site count (string) */
    function drawStubBox(b,col,dashed,text,tag){
      const tagW=ctx.measureText(tag).width;
      boxFrame(b,col,dashed);
      ctx.fillText(fitText(text, b.w-tagW-3*BOX_PAD), b.x+BOX_PAD, b.y+16);
      ctx.globalAlpha=0.6; ctx.fillText(tag, b.x+b.w-BOX_PAD-tagW, b.y+16);
      ctx.globalAlpha=1;
    }
    // the floor panel's measures, in screen pixels: a function box's height
    // (two lines) and a stub's (one); the gaps between columns and below each
    // row of boxes, where lines run; the panel's inner margin, its head and
    // one row of text; the gap that parts the grid from the stub column, and
    // the gap between two stubs; the room the head's folder marker takes
    // before the path; how far right of the grid the lane runs that stub
    // lines go down; the room between the boxes and the text under them; how
    // far below or above its dot a panel hangs
    const BOX_H=36, STUB_H=24, GAP_X=24, GAP_Y=28, PAD=16, HEAD=22, LINE_H=16,
      STUB_GAP=56, STUB_Y=8, MARK_W=14, STUB_LANE=36, TEXT_GAP=6, HANG=28;
    const MONO="11px 'JetBrains Mono',monospace", SANS="12px 'DM Sans',sans-serif";
    // a function box's second line: its line, and its mark when it carries one
    const floorTag=m=>":"+m.line+(m.mark ? " · "+m.mark : "");
    // a stub's callee file inside its isolate, and its call sites
    const stubText=st=>"→ "+isolate(st.label), stubTag=st=>"×"+st.sites;
    /* The note under a panel with room for only the first of a file's
       functions by line, or null when every one is drawn: how many are
       drawn, how many are not, and that the file's Library page lists them.
       @param shown: the functions drawn (number)
       @param total: the file's functions (number)
       @return: the note, e.g. The boxes are this file's first 40 functions by
         line; 110 more are not shown here for lack of room, and the file's
         Library page lists all 150. (string or null) */
    function hiddenFunctionsNote(shown, total){
      const hidden=total-shown;
      if(!hidden) return null;
      if(!shown) return "This file's "+countNoun(total, "function", "functions")+countWord(total, " is", " are")+
        " not shown here for lack of room; the file's Library page lists "+countWord(total, "it.", "them all.");
      return countWord(shown, "The box is this file's first function by line; ",
        "The boxes are this file's first "+shown+" functions by line; ")+
        hidden+" more "+countWord(hidden, "is", "are")+" not shown here for lack of room, and the"+
        " file's Library page lists all "+total+".";
    }
    /* The note under a panel whose stub column has room for only some of the
       files this file calls, or null when every stub is drawn: how many are
       drawn, how many are not, and that the file's Library page lists them.
       @param shown: the stubs drawn (number)
       @param total: the files this file calls, one stub each (number)
       @return: the note, e.g. The stubs show 17 of the 30 files this file
         calls; 13 more are not shown here for lack of room, and the file's
         Library page lists them all. (string or null) */
    function hiddenStubsNote(shown, total){
      const hidden=total-shown;
      if(!hidden) return null;
      if(!shown) return "The "+countNoun(total, "file", "files")+countWord(total, " this file calls is", " this file calls are")+
        " not shown here for lack of room; the file's Library page lists "+countWord(total, "it.", "them all.");
      return countWord(shown, "The stub shows 1", "The stubs show "+shown)+" of the "+total+
        " files this file calls; "+hidden+" more "+countWord(hidden, "is", "are")+
        " not shown here for lack of room, and the file's Library page lists them all.";
    }
    /* The part of the stage an open file's panel may cover, measured fresh
       since the stage resizes and the key opens: the stage inset 8px, below
       the level label across its top left and left of the zoom buttons, the
       key button and, while it is shown, the key down its right. The hint is
       not in the way: it is hidden while a file is open.
       @return: {left, top, right, bottom} in stage pixels (object) */
    function floorArea(){
      const stageRect=cv.getBoundingClientRect();
      const rectOf=el=>{ const r=el.getBoundingClientRect();
        return {left:r.left-stageRect.left, top:r.top-stageRect.top,
                right:r.right-stageRect.left, bottom:r.bottom-stageRect.top}; };
      const area={left:8, top:8, right:vw-8, bottom:vh-8};
      // the level label, when it stands in the stage's upper half
      const level=rectOf(container.querySelector(".wm-level"));
      if(level.bottom>0 && level.bottom<vh/2) area.top=Math.max(area.top, level.bottom+8);
      // the controls that stand, laid out, in the stage's right half
      [container.querySelector(".wm-zoomctl"), container.querySelector(".wm-keybtn")]
        .concat(keyEl.hidden ? [] : [keyEl]).map(rectOf)
        .filter(r=>r.right>r.left && r.left>vw/2)
        .forEach(r=>{ area.right=Math.min(area.right, r.left-8); });
      return area;
    }
    /* Where everything of one open file's panel stands, in screen pixels,
       and what it says, worked out before anything is painted, so the probe
       reports the very notes the frame paints.
       Steps: size every function box to the longer of its name and its tag,
       and every stub to its callee name and site count, each capped; lay the
       boxes out, first by line, in as many columns as the free part of the
       stage leaves beside the stub column; then cut the rows of boxes and
       the stubs drawn until the head, the boxes, the stubs, the wrapped
       sentence and the wrapped notes, the counted notes of what has no room
       among them, fit the free part's height; hang the panel below the dot
       where it fits there, else above it, else as near below it as the free
       part allows, kept inside the free part sideways; place each box row
       by row and each stub down the column, the grid and the column centred
       together; route each call between two drawn boxes and each stub line
       from a drawn credited function.
       @param entry: one open entry from floorFor (object)
       @return: {n, col, x, y, w, h, hang, count, boxes: [{node, box}],
         stubs: [{stub, box}], lines: [{points, dashed}], said, saidTop,
         notes} -- `col` the folder's colour; `hang` the line from the dot to
         the panel, or null when the panel covers the dot; `notes` the notes
         painted under the sentence, the counted notes of what has no room
         first (object) */
    function floorLayout(entry){
      const n=N[entry.index], p=toScreen(n.x,n.y), area=floorArea();
      const areaW=area.right-area.left, areaH=area.bottom-area.top;
      // the boxes in line order, so the first by line are the ones drawn
      const nodes=entry.nodes.slice().sort((a,b)=>a.line-b.line);
      const count=nodes.length, stubCount=entry.stubs.length;
      ctx.font=MONO;
      // wide enough for the longer of a box's two lines, within the cap
      const boxW=Math.min(240, Math.max(96, ...nodes.map(m=>
        Math.max(ctx.measureText(m.name).width, ctx.measureText(floorTag(m)).width)+2*BOX_PAD+4)));
      const stubW=Math.min(220, Math.max(96, ...entry.stubs.map(st=>
        ctx.measureText(stubText(st)).width+ctx.measureText(stubTag(st)).width+28)));
      // the stub column's width, with the gap that parts it from the grid
      const stubCol=stubCount ? stubW+(count ? STUB_GAP : 0) : 0;
      const maxW=Math.max(boxW+stubCol+2*PAD, Math.min(areaW, 760));
      const cols=Math.max(1, Math.min(count, Math.floor((maxW-stubCol-2*PAD+GAP_X)/(boxW+GAP_X))));
      const gridW=count ? cols*boxW+(cols-1)*GAP_X : 0;
      const w=Math.max(gridW+stubCol+2*PAD, Math.min(areaW, 420));
      ctx.font=SANS;
      // fewer rows and stubs each time through, until everything fits the
      // height; fewer drawn can lengthen the counted notes, so the text is
      // wrapped anew
      let rows=Math.ceil(count/cols), stubsShown=stubCount, notes, said;
      for(;;){
        notes=[hiddenFunctionsNote(Math.min(count, rows*cols), count),
          hiddenStubsNote(stubsShown, stubCount)].filter(Boolean).concat(entry.notes);
        said=[entry.sentence].concat(notes).filter(Boolean)
          .reduce((all,text)=>all.concat(wrapText(text, w-2*PAD)), []);
        // the height left for the boxes once the head and the text have theirs
        const room=areaH-HEAD-PAD-(said.length ? TEXT_GAP+said.length*LINE_H : 0)-PAD;
        const rowsFit=Math.max(0, Math.floor(room/(BOX_H+GAP_Y)));
        const stubsFit=Math.max(0, Math.floor((room+STUB_Y)/(STUB_H+STUB_Y)));
        if(rows<=rowsFit && stubsShown<=stubsFit) break;
        rows=Math.min(rows, rowsFit); stubsShown=Math.min(stubsShown, stubsFit);
      }
      const shown=nodes.slice(0, Math.min(count, rows*cols));
      // every row of boxes keeps the gap below it, the last one too, for the
      // lines that run across the grid
      const gridH=rows*(BOX_H+GAP_Y);
      const stubH=stubsShown ? stubsShown*STUB_H+(stubsShown-1)*STUB_Y : 0;
      const bodyH=Math.max(gridH, stubH);
      const h=HEAD+PAD+bodyH+(bodyH&&said.length ? TEXT_GAP : 0)+said.length*LINE_H+PAD;
      const below=p.y+HANG, above=p.y-HANG-h;
      const y=below+h<=area.bottom ? below : above>=area.top ? above
        : Math.max(area.top, Math.min(below, area.bottom-h));
      const x=Math.max(area.left, Math.min(p.x-w/2, area.right-w));
      // the line that hangs the panel from the dot ends on the panel's nearer edge
      const hangX=Math.min(Math.max(p.x,x+8),x+w-8);
      const hang=p.y+6<=y ? [[p.x,p.y+6],[hangX,y]] : p.y-6>=y+h ? [[p.x,p.y-6],[hangX,y+h]] : null;
      const left=x+(w-gridW-stubCol)/2, top=y+HEAD+PAD;
      const grid={left, top, boxW, boxH:BOX_H, gapX:GAP_X, gapY:GAP_Y, cols, stubLane:left+gridW+STUB_LANE};
      const at=new Map();
      shown.forEach((m,k)=>{ const row=Math.floor(k/cols), column=k%cols;
        at.set(m.id, {x:left+column*(boxW+GAP_X), y:top+row*(BOX_H+GAP_Y), w:boxW, h:BOX_H,
          row, col:column}); });
      const stubs=entry.stubs.slice(0, stubsShown).map((st,k)=>({stub:st,
        box:{x:left+gridW+(count ? STUB_GAP : 0), y:top+k*(STUB_H+STUB_Y), w:stubW, h:STUB_H}}));
      // each call between two drawn boxes, then each stub line from a drawn
      // credited function, numbered so lines sharing a gap stand apart
      const lines=[];
      entry.edges.forEach(e=>{ const a=at.get(e.s), b=at.get(e.t);
        if(a&&b) lines.push({points:callRoute(grid, a, b, lines.length), dashed:e.dashed}); });
      stubs.forEach(({stub, box})=>{ const a=stub.s ? at.get(stub.s) : null;
        if(a) lines.push({points:stubRoute(grid, a, box, lines.length), dashed:stub.dashed}); });
      return {n, col:folderColor[n.f]||"#ff00ff", x, y, w, h, hang, count,
        boxes:shown.map(m=>({node:m, box:at.get(m.id)})), stubs, lines, said,
        saidTop:top+bodyH+(bodyH ? TEXT_GAP : 0), notes};
    }
    /* Paints one open file's panel where floorLayout placed it: the panel,
       opaque over the map, and the line that hangs it from the file's dot;
       the head, a small square in the folder's colour, then the file's path
       inside its isolate, cut from its start to the room the function count
       leaves, and the count on its own, in the theme's own ink; the call and
       stub lines; the boxes over them, a function's name above its line and
       mark, a stub's callee file beside its sites; then the sentence and the
       notes. A box marked not traced, and a stub matched by name only, has a
       dashed border; a stub no drawn function is credited with stands with
       no line.
       @param layout: one panel, from floorLayout (object) */
    function paintFloor(layout){
      const {x, y, w, h, col}=layout;
      ctx.globalAlpha=1; ctx.fillStyle=PALETTE.bg;
      roundRectPath(x,y,w,h,8); ctx.fill();
      ctx.strokeStyle=col; ctx.lineWidth=1.5; ctx.stroke();
      if(layout.hang){ ctx.beginPath(); ctx.moveTo(layout.hang[0][0], layout.hang[0][1]);
        ctx.lineTo(layout.hang[1][0], layout.hang[1][1]); ctx.stroke(); }
      ctx.fillStyle=col; ctx.fillRect(x+PAD, y+8, MARK_W-6, MARK_W-6);
      ctx.fillStyle=PALETTE.labelFg; ctx.font="700 "+SANS;
      const countText="  ·  "+countNoun(layout.count, "function", "functions");
      const pathText=isolate(fitStart(layout.n.id, w-2*PAD-MARK_W-ctx.measureText(countText).width));
      ctx.fillText(pathText, x+PAD+MARK_W, y+16);
      ctx.fillText(countText, x+PAD+MARK_W+ctx.measureText(pathText).width, y+16);
      ctx.strokeStyle=PALETTE.labelFg; ctx.fillStyle=PALETTE.labelFg; ctx.lineWidth=1.2;
      layout.lines.forEach(line=>drawLine(line.points, line.dashed));
      ctx.setLineDash([]); ctx.globalAlpha=1;
      ctx.font=MONO;
      layout.boxes.forEach(({node, box})=>drawFunctionBox(box, col, !node.traced, node.name, floorTag(node)));
      layout.stubs.forEach(({stub, box})=>drawStubBox(box, col, stub.dashed, stubText(stub), stubTag(stub)));
      ctx.font=SANS; ctx.fillStyle=PALETTE.labelFg;
      layout.said.forEach((row,k)=>ctx.fillText(row, x+PAD, layout.saidTop+12+k*LINE_H));
    }

    /* ---------- draw ---------- */
    let drawQueued=false;
    function requestDraw(){ if(!drawQueued){drawQueued=true; requestAnimationFrame(draw);} }
    function levelName(){ const z=cam.s/fitScale;
      return z<2.2 ? "ISLANDS" : z<7 ? "NEIGHBOURHOODS"
        : z<FUNCTIONS_ZOOM ? "FILES" : "FUNCTIONS"; }
    function draw(now){
      drawQueued=false;
      if(anim) anim.step(now||performance.now());
      if(grav) grav.step(now||performance.now());
      if(gatherAnim) gatherAnim.step(now||performance.now());
      ctx.setTransform(dpr,0,0,dpr,0,0);
      ctx.fillStyle=PALETTE.bg; ctx.fillRect(0,0,vw,vh);
      const z=cam.s/fitScale;
      lvlEl.textContent = levelName()+"  ·  "+z.toFixed(1)+"x";

      ctx.fillStyle=PALETTE.star;
      stars.forEach(s=>{ const p=toScreen(s[0],s[1]);
        if(p.x>-5&&p.x<vw+5&&p.y>-5&&p.y<vh+5){ctx.beginPath();
          ctx.arc(p.x,p.y,s[2],0,7);ctx.fill();} });

      if(z<3.2){ ctx.globalAlpha=Math.max(0,1-(z-1.6)/1.6);
        data.folders.forEach(f=>{ const name=f[0];
          const members=live.filter(i=>N[i].f===name); if(members.length<3)return;
          let mx=0,my=0; members.forEach(i=>{mx+=N[i].x;my+=N[i].y;});
          mx/=members.length; my/=members.length;
          let r=0; members.forEach(i=>{const dx=N[i].x-mx,dy=N[i].y-my;
            r=Math.max(r,Math.sqrt(dx*dx+dy*dy));});
          const p=toScreen(mx,my), col=folderColor[name];
          ctx.fillStyle=col+PALETTE.tint; ctx.beginPath();
          ctx.arc(p.x,p.y,(r+55)*cam.s,0,7); ctx.fill();
          ctx.fillStyle=col; ctx.font="700 12px 'DM Sans',sans-serif";
          ctx.fillText(name+"  "+f[1], p.x-(r*cam.s)*0.5, p.y-(r+65)*cam.s); });
        ctx.globalAlpha=1; }

      /* arrowheads draw only past this zoom floor: the far view stays
         calm and the edge pass pays for triangles only when direction
         can actually be read */
      const ARROW_MIN_ZOOM=3;
      /* the head's base size is a fixed screen-pixel floor: a head
         scaled only by stroke width disappears on thin edges */
      const ARROW_HEAD_PX=11;
      /* edges — two-tone: each HALF wears the FAR node's colour.
         Unproven edges (matched by name, never proven by the scanner)
         DRAW rather than hide — dashed, dimmer and headless, so the
         claim is visible but never dressed as a proven edge */
      E.forEach(e=>{ const unp=e.k==="unp";
        if(e.k==="call"&&!filter.call)return;
        if(e.k==="inc"&&!filter.inc)return;
        if(!nodePasses(N[e.s])||!nodePasses(N[e.t]))return;
        const p=toScreen(N[e.s].x,N[e.s].y), q=toScreen(N[e.t].x,N[e.t].y);
        if((p.x<0&&q.x<0)||(p.x>vw&&q.x>vw)||(p.y<0&&q.y<0)||(p.y>vh&&q.y>vh))return;
        let a=0.18+Math.min(0.22,e.w*0.02);
        let wdt=e.k==="call"?Math.min(3.4,1.0+Math.log(1+e.w)):0.8;
        if(focus>=0){ a=(e.s===focus||e.t===focus)?0.9:0.04; }
        else if(traced){ const inT=(N[e.s].f===traced||N[e.t].f===traced);
          a=inT?0.75:0.03; }
        if(unp){ a*=0.5; }
        const cs=folderColor[N[e.s].f]||"#ff00ff", ct=folderColor[N[e.t].f]||"#ff00ff";
        let stroke;
        if(cs===ct){ stroke=cs; }
        else { const g=ctx.createLinearGradient(p.x,p.y,q.x,q.y);
          g.addColorStop(0,ct); g.addColorStop(0.47,ct);
          g.addColorStop(0.53,cs); g.addColorStop(1,cs); stroke=g; }
        ctx.strokeStyle=stroke; ctx.globalAlpha=a; ctx.lineWidth=wdt;
        if(unp){ ctx.setLineDash([3,4]); }
        ctx.beginPath(); ctx.moveTo(p.x,p.y);
        const mx=(p.x+q.x)/2, my=(p.y+q.y)/2 - Math.min(40,Math.abs(p.x-q.x)*0.12);
        ctx.quadraticCurveTo(mx,my,q.x,q.y); ctx.stroke();
        if(unp){ ctx.setLineDash([]); return; }
        /* direction arrowhead at the target end: tangent taken from the
           curve's control point, tip pulled back to the target disc's
           rim, filled with the stroke colour local to that end */
        if(z>=ARROW_MIN_ZOOM && Math.hypot(q.x-p.x,q.y-p.y)>=16){
          const tr=Math.min((N[e.t].d===0?1.8:(2.6+Math.sqrt(N[e.t].d)*1.15))*Math.sqrt(z)*0.9,16);
          const adx=q.x-mx, ady=q.y-my, adl=Math.hypot(adx,ady)||1;
          const ux=adx/adl, uy=ady/adl, ah=ARROW_HEAD_PX+wdt;
          const tx=q.x-ux*(tr+1), ty=q.y-uy*(tr+1);
          ctx.fillStyle=cs;
          ctx.beginPath(); ctx.moveTo(tx,ty);
          ctx.lineTo(tx-ux*ah-uy*ah*0.45, ty-uy*ah+ux*ah*0.45);
          ctx.lineTo(tx-ux*ah+uy*ah*0.45, ty-uy*ah-ux*ah*0.45);
          ctx.closePath(); ctx.fill();
          ctx.strokeStyle=PALETTE.bg; ctx.lineWidth=1.2; ctx.stroke();
        } });
      ctx.globalAlpha=1;

      N.forEach((n,i)=>{ const p=toScreen(n.x,n.y);
        if(p.x<-30||p.x>vw+30||p.y<-30||p.y>vh+30)return;
        if(!nodePasses(n))return;
        /* the fallback colour is deliberately an impossible magenta: a
           fallback equal to a palette colour would render a colour-lookup
           miss identically to a legitimate node of that folder, making the
           failure invisible. No palette entry uses magenta, so a failed
           lookup is visible */
        const col=folderColor[n.f]||"#ff00ff";
        const isOrph=n.d===0;
        let r=isOrph?1.8:(2.6+Math.sqrt(n.d)*1.15);
        r=Math.min(r*Math.sqrt(z)*0.9, 16);
        let alpha=nodeAlphaCap(n);
        if(focus>=0){ const isN = i===focus||conn[focus].some(e=>e.s===i||e.t===i);
          alpha = isN?1:0.15; }
        else if(traced){ alpha = n.f===traced?1:0.18; }
        ctx.globalAlpha=alpha;
        if(!isOrph&&n.d>4){ ctx.fillStyle=col+"2a"; ctx.beginPath();
          ctx.arc(p.x,p.y,r*2.1,0,7); ctx.fill(); }
        ctx.fillStyle=col; ctx.beginPath(); ctx.arc(p.x,p.y,r,0,7); ctx.fill();
        if(i===focus){ ctx.strokeStyle="#e8b04b"; ctx.lineWidth=2;
          ctx.beginPath(); ctx.arc(p.x,p.y,r+5,0,7); ctx.stroke(); } });
      ctx.globalAlpha=1;

      if(pulse){ const t=(performance.now()-pulse.t0)/500;
        if(t>=1){pulse=null;} else if(t>=0){ const p=toScreen(pulse.x,pulse.y);
          ctx.strokeStyle="rgba(232,176,75,"+(1-t)+")"; ctx.lineWidth=2;
          ctx.beginPath(); ctx.arc(p.x,p.y,10+t*40,0,7); ctx.stroke(); } }

      /* labels — re-dealt every frame, greedy by degree, no overlaps */
      const boxes=[], cand=[];
      N.forEach((n,i)=>{ const p=toScreen(n.x,n.y);
        if(p.x<-10||p.x>vw+10||p.y<-10||p.y>vh+10)return;
        if(n.d===0&&z<6)return;
        if(!nodePasses(n)||nodeAlphaCap(n)<0.4)return;
        let vis=focus>=0 ? (i===focus||conn[focus].some(e=>e.s===i||e.t===i))
            : traced? n.f===traced : true;
        if(vis) cand.push([i,p]); });
      cand.sort((a,b)=>N[b[0]].d-N[a[0]].d);
      const budget = z<2.2? 14 : z<7? 45 : 400;
      ctx.font="11px 'JetBrains Mono',monospace";
      let placed=0;
      for(const [i,p] of cand){ if(placed>=budget)break;
        const name=N[i].id.split("/").pop();
        const w=ctx.measureText(name).width+10, h=15;
        const bx=p.x+8, by=p.y-7;
        if(bx+w>vw||by<0)continue;
        let clash=false;
        for(const b of boxes){ if(bx<b[0]+b[2]&&b[0]<bx+w&&by<b[1]+b[3]&&b[1]<by+h){clash=true;break;} }
        if(clash)continue;
        boxes.push([bx,by,w,h]); placed++;
        ctx.fillStyle=PALETTE.labelBg; ctx.fillRect(bx,by,w,h);
        ctx.fillStyle = (focus>=0&&i===focus)?"#e8b04b":PALETTE.labelFg;
        ctx.fillText(name,bx+5,by+11); }

      // the open file's floor, over everything else on the canvas; the
      // stage's hint is hidden while one is open, so it never covers it
      const layouts=floorEntries().map(floorLayout);
      hintEl.style.visibility=layouts.length ? "hidden" : "";
      layouts.forEach(paintFloor);
      openPanels=layouts.map(l=>({left:l.x, top:l.y, right:l.x+l.w, bottom:l.y+l.h}));

      if(focus>=0) positionCard(focus);
      if(anim||grav||gatherAnim||pulse) requestDraw();
    }
    function loop(){ requestDraw(); }

    /* ---------- interactions ---------- */
    let dragging=false, moved=false, lx=0, ly=0;
    const onDown=e=>{dragging=true;moved=false;lx=e.clientX;ly=e.clientY;
      cv.classList.add("wm-dragging");};
    const onMove=e=>{ if(!dragging)return;
      const dx=e.clientX-lx, dy=e.clientY-ly;
      if(Math.abs(dx)+Math.abs(dy)>3)moved=true;
      cam.x-=dx/cam.s; cam.y-=dy/cam.s; lx=e.clientX; ly=e.clientY; requestDraw(); };
    const onUp=e=>{ if(!dragging)return; dragging=false;
      cv.classList.remove("wm-dragging");
      if(!moved){ const r=cv.getBoundingClientRect();
        const w=toWorld(e.clientX-r.left, e.clientY-r.top);
        let best=-1,bd=1e9;
        N.forEach((n,i)=>{ const dx=n.x-w.x, dy=n.y-w.y, d=dx*dx+dy*dy;
          if(d<bd){bd=d;best=i;} });
        const hitR = 14/cam.s;
        if(best>=0 && bd < hitR*hitR) setFocus(best,false); else releaseFocus(); }
      scheduleAuto(); };
    const onWheel=e=>{ e.preventDefault();
      const r=cv.getBoundingClientRect();
      const before=toWorld(e.clientX-r.left, e.clientY-r.top);
      cam.s *= e.deltaY<0 ? 1.18 : 1/1.18; clampCam();
      const after=toWorld(e.clientX-r.left, e.clientY-r.top);
      cam.x += before.x-after.x; cam.y += before.y-after.y; requestDraw();
      scheduleAuto(); };
    const onKey=e=>{ if(e.key==="Escape") releaseFocus(); };
    const onDbl=e=>{ const r=cv.getBoundingClientRect();
      const w=toWorld(e.clientX-r.left, e.clientY-r.top);
      let best=-1,bd=1e9;
      N.forEach((n,i)=>{ const dx=n.x-w.x, dy=n.y-w.y, d=dx*dx+dy*dy;
        if(d<bd){bd=d;best=i;} });
      const hitR = 14/cam.s;
      if(best>=0 && bd < hitR*hitR && typeof self.onFileOpen==="function")
        self.onFileOpen(N[best].id); };
    cv.addEventListener("mousedown",onDown);
    addEventListener("mousemove",onMove);
    addEventListener("mouseup",onUp);
    cv.addEventListener("wheel",onWheel,{passive:false});
    addEventListener("keydown",onKey);
    cv.addEventListener("dblclick",onDbl);

    container.querySelector("[data-z='in']").onclick=
      ()=>{cam.s*=1.45;clampCam();requestDraw();scheduleAuto();};
    container.querySelector("[data-z='out']").onclick=
      ()=>{cam.s/=1.45;clampCam();requestDraw();scheduleAuto();};
    container.querySelector("[data-z='fit']").onclick=
      ()=>{const c=computeFit(); flyTo(c.x,c.y,fitScale,reduced?0:500);};

    /* chips — computed from THIS repo's data, never assumed */
    data.folders.forEach(f=>{ const [name,count]=f;
      const el=document.createElement("span"); el.className="wm-chip"; el.tabIndex=0;
      /* THE FOLDER LEGEND IS DRAWN WHEN THE PAGE OPENS, so `name` -- a scanned
         folder name -- decided markup here with no click. It goes through the
         one shared escaper. `folderColor[name]` does NOT: it lands in a style
         value, where entity-escaping stops an attribute breaking out and does
         nothing about CSS, and it is `PAL[i % PAL.length]` from a hard-coded
         hex array, so the folder name is only the KEY and the value is always
         a palette constant. `count` is a number. */
      el.innerHTML="<span class='wm-sw' style='background:"+folderColor[name]+"'></span>"
        +escMarkup(name)+" "+count;
      el.onclick=()=>{ traced = traced===name? null : name;
        chipbar.querySelectorAll(".wm-chip").forEach(c=>c.classList.remove("wm-on"));
        if(traced) el.classList.add("wm-on");
        releaseFocus(true); requestDraw(); };
      chipbar.appendChild(el); });
    const caption=document.createElement("span"); caption.className="wm-right";
    caption.textContent="every chip is drawn from this repository's scan · engine "+data.engine;
    chipbar.appendChild(caption);

    /* ---------- boot ---------- */
    const ro=new ResizeObserver(()=>{ dpr=window.devicePixelRatio||1;
      vw=cv.clientWidth; vh=cv.clientHeight;
      cv.width=vw*dpr; cv.height=vh*dpr; requestDraw(); });
    ro.observe(cv);
    dpr=window.devicePixelRatio||1; vw=cv.clientWidth; vh=cv.clientHeight;
    cv.width=vw*dpr; cv.height=vh*dpr;
    const c0=computeFit(); cam.x=c0.x; cam.y=c0.y; cam.s=fitScale; requestDraw();

    /* ---------- public surface ---------- */
    this.flyToFile = function(query){
      const q=(query||"").trim().toLowerCase(); if(!q)return false;
      // prefer the most-connected match — flying to an orphan when a
      // load-bearing file shares the name answers the wrong question
      let hit=-1,bd=-1;
      N.forEach((n,i)=>{ if(n.id.toLowerCase().includes(q)&&n.d>bd){bd=n.d;hit=i;} });
      if(hit<0)return false;
      const n=N[hit];
      flyTo(n.x,n.y,fitScale*10,reduced?0:650);
      pulse={x:n.x,y:n.y,t0:performance.now()+(reduced?0:650)}; loop();
      return true;
    };
    this.fitAll = function(){ const c=computeFit(); flyTo(c.x,c.y,fitScale,reduced?0:500); };
    /* Coerces m to a number and clamps it into [0.5, 1] as the zoom-out
       floor's own multiplier on fitScale, then re-clamps the current
       camera and redraws so a floor raised past where the camera
       already sits takes effect immediately rather than on the next pan
       or zoom. A non-numeric m (Number() gives NaN) falls back to 1, the
       map's own floor, rather than letting NaN through to clampCam and
       blanking the whole map. */
    this.setFloorMultiplier = function(m){
      const n = Number(m);
      floorMult = Number.isFinite(n) ? Math.max(0.5, Math.min(1, n)) : 1;
      clampCam(); requestDraw();
    };
    this.gather = function(fileIds, worldPoint){ gather(fileIds, worldPoint); };
    this.release = function(){ release(); };
    this.destroy = function(){
      ro.disconnect();
      cv.removeEventListener("mousedown",onDown);
      removeEventListener("mousemove",onMove);
      removeEventListener("mouseup",onUp);
      cv.removeEventListener("wheel",onWheel);
      removeEventListener("keydown",onKey);
      cv.removeEventListener("dblclick",onDbl);
      clearTimeout(autoT);
      container.innerHTML="";
    };
    this.onFileOpen = null;
    // optional caller-registered provider of extra focus-card obstacle
    // rects, read fresh at each corner pick — see PUBLIC SURFACE above
    this.cardObstacles = null;
    this.setTheme = function(t){ PALETTE = THEMES[t] || THEMES.dark; requestDraw(); };
    this.folderColors = folderColor;
    this.setFilter = function(f){ Object.assign(filter, f); requestDraw(); };
    this.getFilter = function(){ return {minDeg:filter.minDeg, orphan:filter.orphan,
      inc:filter.inc, call:filter.call}; };
    /* probe/debug window into internals — NOT part of the contract */
    this._state = function(){ return {focus:focus, focusAuto:focusAuto,
      scale:cam.s, fitScale:fitScale, zoom:cam.s/fitScale,
      level:levelName(), traced:traced,
      focusId: focus>=0? N[focus].id : null,
      floor: floorEntries().map(floorReading)}; };
    // the Filter panel's count, with its noun in both numbers
    this._filterStats = function(){ return {
      match: N.filter(nodePasses).length, total: N.length, one: "file", label: "files"}; };
    this._internals = {N:N, E:E, conn:conn, cam:cam};
  }
}
