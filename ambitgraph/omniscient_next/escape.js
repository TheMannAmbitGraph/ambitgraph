/* OMNISCIENT NEXT module, served first. It holds what every other module
   calls: the one escaper every markup sink in the page goes through, an
   attribute run written through it, the one way a count is written with its
   noun, and the few small DOM idioms the views share -- an element made with
   its class, a text child, a key listener for a control that plays a button,
   and the control an event landed in.

   The escaper is the one implementation on purpose: a hand-copied
   escaper per view drifts, and the two-character kind escapes `&` and `<`
   and neither quote, while a value placed inside a quoted attribute
   needs both quotes or one unescaped quote ends the attribute early and
   everything after it is read as markup.

   WHY IT IS A MODULE-SCOPE FUNCTION AND NOT A METHOD. Every module is
   concatenated into one script, so load order is the only import mechanism
   this page has: a function declared at module scope in the first module is
   in scope for every module after it. A method would be reachable only
   through its own class's instance, which would push every other view to
   copy it.

   WHAT IT IS NOT. It is correct for text between tags and for a value inside
   a quoted attribute, and it is NOT a defence for two other contexts:
     * a URL in `href`/`src` needs its SCHEME checked -- entity-escaping
       `javascript:` leaves it executable -- and no sink in these modules
       builds a URL from an interpolated value today, which a test pins;
     * a value inside `style` needs its own grammar checked, because ending
       the attribute is not the only way to abuse CSS. Those sinks carry a
       stated reason for why their value cannot be hostile instead. */
"use strict";

/* The five characters that change how markup is read, every one of them.
   THE AMPERSAND IS REPLACED FIRST and the order is load-bearing: `&` is the
   first character of every replacement this function writes, so replacing it
   after any other substitution would escape that substitution's own output
   and the page would draw `&amp;lt;` where a reader expects `<`. */
function escMarkup(value) {
  const text = String(value);
  return text
    .replace(/&/g, "&amp;")    // first, or it eats the escapes written below
    .replace(/</g, "&lt;")     // opens a tag
    .replace(/>/g, "&gt;")     // closes one
    .replace(/"/g, "&quot;")   // ends a double-quoted attribute value
    .replace(/'/g, "&#39;");   // ends a single-quoted one
}

/* An attribute run for markup: each name="value" pair of `attrs`, in the
   order the object lists them, one space apart. Every value goes through
   the escaper, so no value can end its attribute early. */
function markupAttrs(attrs) {
  return Object.keys(attrs)
    .map(name => name + '="' + escMarkup(attrs[name]) + '"')
    .join(" ");
}

/* A count written with its noun, the noun in the singular for exactly one.
 * Logic: the number goes through the escaper above, because a count the page
 *   data carries is whatever its producer wrote; the nouns are the caller's
 *   own words and are not escaped. A count that is a number escapes to
 *   itself, so the same words serve a text sink as well as a markup one.
 *   It is the shared way to write a counted noun; a script that builds one
 *   itself chooses the noun's number where it builds it.
 * @param number: the count (number)
 * @param one: the noun for a count of one, e.g. "family" (string)
 * @param many: the noun for every other count, zero included, e.g. "families" (string)
 * @return: the escaped number, a space and the noun (string)
 */
function countNoun(number, one, many) {
  return escMarkup(number) + " " + (number === 1 ? one : many);
}

/* A new element of the given tag, carrying the given class. */
function makeElement(tag, className) {
  const element = document.createElement(tag);
  element.className = className;
  return element;
}

/* Appends `text` to `parent` as a text node, so it is drawn as written and
   never read as markup; answers the node appended. */
function appendText(parent, text) {
  return parent.appendChild(document.createTextNode(text));
}

/* The keys a keydown listener made by keyHandler answers. A control that
   plays a button answers Enter alone, or Enter and Space as a native button
   does; Escape closes what a control opened. */
const ENTER_KEYS = ["Enter"];
const PRESS_KEYS = ["Enter", " "];
const ESCAPE_KEYS = ["Escape"];

/* A keydown listener that runs `act` with the event when the key pressed is
   one of `keys`, and leaves every other key alone. It is the listener itself,
   so a caller adds it or assigns it as the element's onkeydown. */
function keyHandler(keys, act) {
  return function (event) {
    if (keys.includes(event.key)) act(event);
  };
}

/* The element an event landed on, or the nearest one around it, carrying
   the attribute data-<name>. Answers null when there is none, and when the
   event has no target or its target cannot be searched (the document, a
   text node), so a caller tests one value. */
function closestWithData(event, name) {
  const target = event.target;
  return target && target.closest ? target.closest("[data-" + name + "]") : null;
}
