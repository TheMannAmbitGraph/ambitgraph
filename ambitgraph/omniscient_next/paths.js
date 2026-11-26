/* Where a file lives — the one place that turns what the run
   recorded into a path a reader can open.

   What it encapsulates: the arithmetic joining the scan's own root to a
   file's repo-relative id, and the path a reader copies. Two
   panes draw that path — the Library's heading line and the Graph's seed
   card — and a second copy of this is how one pane comes to disagree with
   the other about where a file is.

   It decides nothing about appearance: what a pane DRAWS with the path is
   the pane's own business. This module answers only "where", and answers
   nothing at all when the run did not record a root, because half a path
   is worse than none.

   PUBLIC SURFACE:
     fileFolder(root, uid)   {path} — or null when unknowable
     copyPath(path, el)      puts a path on the clipboard, and says so */
"use strict";

/* The folder a file sits in, as one whole path.

   It hands back the PATH and nothing else: a browser refuses a file:
   navigation from the http origin this product serves on, so the panes
   copy the path instead of linking to it. A file: URL returned beside it
   would be a route to the thing that does not work.

   Steps: take the run's recorded root and drop any trailing separator;
   answer null when there is none, because a path built without it would
   be a guess. Otherwise join the root to the file's own folder — a file
   at the root has no folder of its own and keeps the root. */
function fileFolder(root, uid) {
  const base = String(root === undefined || root === null ? "" : root)
    .replace(/[\\/]+$/, "");
  if (!base) return null;
  // everything before the last separator is the folder; a file at the
  // root leaves this empty and keeps the root as its whole location
  const folder = String(uid || "").split("/").slice(0, -1).join("/");
  return {path: folder ? base + "/" + folder : base};
}

/* Puts a path on the clipboard and tells the reader it happened.

   WHY THE PAGE COPIES RATHER THAN OPENS: a browser refuses a file:
   navigation from an http origin, which is the origin this product serves
   on -- measured, the console says "Not allowed to load local resource"
   and nothing moves. So the page hands over the path instead, and says
   exactly that. Nothing here claims to open anything.

   Steps: ask the clipboard API, which needs a secure origin and is
   therefore not always there; fall back to a hidden selection and the
   older copy command; either way flash the word COPIED on the element the
   reader clicked, and put it back afterwards, so the act has an answer.
   A failure says so on the same element rather than failing silently. */
function copyPath(path, el) {
  const told = function (word) {
    if (!el) return;
    const hint = el.parentNode && el.parentNode.querySelector(".lb-copy-hint");
    const target = hint || el;
    const was = target.textContent;
    target.textContent = word;
    setTimeout(function () { target.textContent = was; }, 1200);
  };
  const fallback = function () {
    // no document means no clipboard to reach: this module is also loaded
    // outside a browser, by the suites that run the shipped source under
    // node, and a copy there is a no-op rather than a crash
    if (typeof document === "undefined") { told("copy unavailable"); return; }
    // a detached textarea is the only copy route older browsers offer
    const box = document.createElement("textarea");
    box.value = path;
    box.setAttribute("readonly", "");
    box.style.position = "fixed";
    box.style.left = "-1000px";
    document.body.appendChild(box);
    box.select();
    let ok = false;
    try { ok = document.execCommand("copy"); } catch (e) { ok = false; }
    document.body.removeChild(box);
    told(ok ? "copied" : "copy failed — select the path");
  };
  // the clipboard API, when this page's origin is given one
  const clipboard = typeof navigator === "undefined" ? undefined : navigator.clipboard;
  if (!clipboard || !clipboard.writeText) {
    fallback();
    return;
  }
  clipboard.writeText(path).then(function () { told("copied"); }, fallback);
}
