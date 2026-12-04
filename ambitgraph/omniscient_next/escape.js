/* OMNISCIENT NEXT module, served first. It holds what every other module
   calls: the one escaper every markup sink in the page goes through, an
   attribute run written through it, the one way a count is written with its
   noun and the one way a word is chosen to agree with a count, and the few
   small DOM idioms the views share -- an element made with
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
 *   It is the shared way to write a counted noun, and countWord below is the
 *   shared way to choose a word alone; a script that builds either itself
 *   chooses the noun's number where it builds it.
 * @param number: the count (number)
 * @param one: the noun for a count of one, e.g. "family" (string)
 * @param many: the noun for every other count, zero included, e.g. "families" (string)
 * @return: the escaped number, a space and the noun (string)
 */
function countNoun(number, one, many) {
  return escMarkup(number) + " " + countWord(number, one, many);
}

/* The word alone that agrees with a count: `one` for exactly one, `many` for
 * every other count, zero included.
 * Logic: it serves the words countNoun cannot, because countNoun prints the
 *   number too: a verb or a pronoun that agrees with a count printed earlier
 *   in the sentence ("1 file matches", "it"), and a label drawn apart from its
 *   number. countNoun chooses its noun here, so the two never disagree about
 *   which count is singular.
 * @param number: the count the word agrees with (number)
 * @param one: the word for a count of one, e.g. "matches" or "it" (string)
 * @param many: the word for every other count, e.g. "match" or "them" (string)
 * @return: one of the two words, unescaped (string)
 */
function countWord(number, one, many) {
  return number === 1 ? one : many;
}

/* The plural of an English noun the page holds no pair of words for: "es"
 * after a final s, sh, ch, x or z ("aliases", "boxes"), "ies" in place of a
 * y that follows a consonant ("properties", while "keys" keeps its y), and
 * "s" after any other ending.
 * Logic: a word the page knows is written out with its plural beside it and
 *   never passes through here. This rule serves a word that arrives in the
 *   payload, such as a kind this page has no table entry for, so that every
 *   place naming several of it spells the plural the same way.
 * @param word: the noun for one, in lower case (string)
 * @return: the noun for several (string)
 */
function pluralOf(word) {
  if (/[^aeiou]y$/.test(word)) return word.slice(0, -1) + "ies";
  return word + (/(s|sh|ch|x|z)$/.test(word) ? "es" : "s");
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
