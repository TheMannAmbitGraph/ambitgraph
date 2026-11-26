/* OMNISCIENT NEXT module: the SideRail component. Architecture constraints:
   one view, one class, all CSS class names prefixed to avoid collisions,
   and only the documented public surface is used. */
/* SideRail — the left rail with NESTED quick-nav: entry points
   nested under Graph, categories under Library, each group
   independently openable or closable (both states always allowed).

   THE ONE SECRET IT HIDES: how views and their quick-nav lists
   are shown and switched. It knows keys, labels and children —
   never what a view draws.

   PUBLIC SURFACE:
     new SideRail(el, {items, active, onSwitch})
       items: [{key,label,note, children?:[{label,note,color?,onClick}],
                open?:bool}]
     .setActive(key)
     .setStatus(text)
     .destroy() */
"use strict";

class SideRail {
  constructor(container, opts) {
    this.container = container;
    container.innerHTML =
      '<div class="sr-rail"><div class="sr-items"></div><div class="sr-foot"></div></div>';
    const itemsEl = container.querySelector(".sr-items");
    this._foot = container.querySelector(".sr-foot");
    this._btns = {};
    (opts.items || []).forEach(it => {
      const wrap = makeElement("div", "sr-wrap");
      const b = makeElement("div", "sr-item"); b.tabIndex = 0; b.setAttribute("role", "button");
      b.innerHTML =
        (it.children ? "<span class='sr-caret'>▸</span>" : "<span class='sr-caret sr-blank'></span>") +
        "<span class='sr-label'>" + escMarkup(it.label) + "</span>" +
        (it.note ? "<span class='sr-note'>" + escMarkup(it.note) + "</span>" : "");
      const switchTo = () => { if (typeof opts.onSwitch === "function") opts.onSwitch(it.key); };
      b.querySelector(".sr-label").onclick = switchTo;
      if (it.note) b.querySelector(".sr-note").onclick = switchTo;
      b.addEventListener("keydown", keyHandler(ENTER_KEYS, switchTo));
      wrap.appendChild(b);
      this._btns[it.key] = b;
      if (it.children) {
        const kids = makeElement("div", "sr-kids");
        if (!it.open) kids.hidden = true;
        const caret = b.querySelector(".sr-caret");
        caret.textContent = it.open ? "▾" : "▸";
        caret.tabIndex = 0;
        const toggle = () => {
          kids.hidden = !kids.hidden; caret.textContent = kids.hidden ? "▸" : "▾"; };
        caret.onclick = e => { e.stopPropagation(); toggle(); };
        caret.addEventListener("keydown",
          keyHandler(ENTER_KEYS, e => { e.stopPropagation(); toggle(); }));
        it.children.forEach(c => {
          const k = makeElement("div", "sr-kid"); k.tabIndex = 0; k.setAttribute("role", "button");
          /* c.color is NOT escaped, and that is deliberate rather than an
             omission: it lands inside a style value, where entity-escaping
             stops the attribute breaking out and does nothing about CSS, so
             escaping it would read as a defence it is not. The value is
             internal by construction -- the caller passes folderColors[...],
             filled PAL[i % PAL.length] from a hard-coded hex array, so the
             folder name is only the KEY and the value is always a palette
             constant. The label and the note ARE scanned names and do go
             through the escaper. */
          k.innerHTML = (c.color ? "<span class='sr-dot' style='background:"+c.color+"'></span>" : "") +
            "<span class='sr-klabel'>" + escMarkup(c.label) + "</span>" +
            (c.note ? "<span class='sr-note'>" + escMarkup(c.note) + "</span>" : "");
          k.onclick = () => c.onClick && c.onClick();
          k.addEventListener("keydown", keyHandler(ENTER_KEYS, () => k.onclick()));
          kids.appendChild(k);
        });
        wrap.appendChild(kids);
      }
      itemsEl.appendChild(wrap);
    });
    this.setActive(opts.active);
  }
  setActive(key) {
    for (const k in this._btns)
      this._btns[k].classList.toggle("sr-on", k === key);
  }
  setStatus(text) { this._foot.textContent = text; }
  destroy() { this.container.innerHTML = ""; }
}
