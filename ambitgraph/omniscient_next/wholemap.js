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
   depth; orphans are drawn, never hidden; chips computed from the data. */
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
    const THEMES = {
      dark:  { bg:"#0b0e14", star:"rgba(139,150,168,.35)",
               labelBg:"rgba(11,14,20,.78)", labelFg:"#cfd6e0", tint:"14" },
      light: { bg:"#f4f5f7", star:"rgba(109,118,131,.35)",
               labelBg:"rgba(255,255,255,.85)", labelFg:"#2a3038", tint:"22" },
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
      cardM.textContent=n.in+" inbound · "+n.d+" links · "+n.sy+" symbols · "+n.f+"/";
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
        card.style.top=Math.min(vh-70,Math.max(8,p.y-14))+"px"; return; }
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
      card.style.left=c.left+"px"; card.style.top=c.top+"px"; }
    function hideCard(){ card.style.display="none"; cardCorner=null; }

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

    /* ---------- draw ---------- */
    let drawQueued=false;
    function requestDraw(){ if(!drawQueued){drawQueued=true; requestAnimationFrame(draw);} }
    function levelName(){ const z=cam.s/fitScale;
      return z<2.2 ? "ISLANDS" : z<7 ? "NEIGHBOURHOODS" : "FILES"; }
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
      focusId: focus>=0? N[focus].id : null}; };
    this._filterStats = function(){ return {
      match: N.filter(nodePasses).length, total: N.length, label: "files"}; };
    this._internals = {N:N, E:E, conn:conn, cam:cam};
  }
}
