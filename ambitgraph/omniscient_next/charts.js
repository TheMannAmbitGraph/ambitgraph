/* CodeCharts — one function's own structure, drawn.

   What it encapsulates: how a function's recorded shape becomes a
   picture. It reads the shape rows the run wrote (flow nodes, values,
   calls, counts) and returns markup; it never parses code, never asks
   a model, and never decides what the shape is — the run decided that
   once, and every drawing here is a reading of the same rows.

   Every drawing is a pure function of its row: the same row gives the
   same markup, so two screens can never show one function two ways.

   PUBLIC SURFACE:
     CodeCharts.kinds()                    [{key,label,note}]
     CodeCharts.draw(kind, shape)          one chart's markup
     CodeCharts.legend()                   the key every chart is read with */
"use strict";

const CodeCharts = (function () {

  /* One colour per kind of thing, shared by every chart so a reader
     learns the key once. The values are the page's own tokens, which
     carry their own light and dark values. */
  const COLOUR = {
    step: "var(--c-step)", branch: "var(--c-decision)",
    loop: "var(--c-loop)", call: "var(--c-call)", exit: "var(--c-exit)",
    raise: "var(--c-raise)", jump: "var(--c-loop)", data: "var(--c-data)",
    try: "var(--c-raise)", switch: "var(--c-decision)",
  };

  /* ⛔ THIS MODULE DECLARES NO ESCAPER. A local one is the shape that goes
     wrong -- two characters, `&` and `<`, blind to both quotes -- and a test
     refuses any second escaper by its behaviour rather than by its name.

     `esc` below is the SHARED escaper, bound once at module scope. It is a
     binding and not a re-implementation, so this module cannot drift from the
     page's other sinks: there is one body to repair if it is ever wrong. The
     served module list puts escape.js before this file, which is what makes
     the name resolve at all -- load order is this page's only import
     mechanism. */
  const esc = escMarkup;

  /* Whether a test's text is one plain name, attribute or call, which "not"
   * negates whole without parentheses.
   * Logic: a dotted name alone qualifies, and so does a dotted name followed
   *   by one argument list whose closing parenthesis is the text's last
   *   character. Parentheses are counted only in a text that holds no quote
   *   and no `#`, where every parenthesis is the code's own; a label the
   *   producer cut short never closes its list, so it never qualifies.
   * @param text: the test as the producer cut it (string)
   * @return: true when "not" placed before the text negates all of it (boolean)
   */
  function plainOperand(text) {
    const callee = /^[A-Za-z_][\w.]*/.exec(text);
    if (!callee) return false;
    if (callee[0].length === text.length) return true;
    if (text[callee[0].length] !== "(" || /["'#]/.test(text)) return false;
    // the argument list that opens after the name must close on the last character
    let depth = 0;
    for (let at = callee[0].length; at < text.length; at++) {
      if (text[at] === "(") depth++;
      else if (text[at] === ")" && --depth === 0) return at === text.length - 1;
    }
    return false;
  }

  /* The words for a test's no answer: the whole test, negated.
   * Logic: "not " goes straight before a plain name, attribute or call; any
   *   other test is wrapped in parentheses first, because "not a or b" reads
   *   as (not a) or b.
   * @param text: the test as the producer cut it (string)
   * @return: the no answer's words (string)
   */
  function notWords(text) {
    return plainOperand(text) ? "not " + text : "not (" + text + ")";
  }

  /* ---- the arms: every list of nodes one node holds ---- */

  /* Every arm one flow node holds, in the order the code runs them, each
   * with the words that say when it runs.
   * Logic: a branch holds its two answers; a loop its rounds and its else;
   *   a try its body, each handler, its else and its finally; a match each
   *   case. The kinds and keys are written here as the producer writes them
   *   (pyshapes.ARMS_BY_KIND); the chart tests draw rows with a node under
   *   every pair of that table. An arm the producer left out of a node is
   *   skipped, never invented.
   * @param node: one flow node (object)
   * @return: [{key, words, line, nodes}] in run order; `words` is "" for a
   *   try's own body, which runs with no condition (array)
   */
  function arms(node) {
    const found = [];
    /* Record one arm; an arm the producer left out of this node is skipped,
     * never invented.
     * @param key: the producer's key for the arm (string)
     * @param words: when the arm runs, in words (string)
     * @param line: the source line the arm opens on (number)
     * @param nodes: the arm's nodes, or nothing when the node has no such arm (array)
     */
    const add = (key, words, line, nodes) => {
      if (nodes) found.push({ key, words, line, nodes });
    };
    if (node.kind === "branch") {
      add("yes", node.text, node.line, node.yes);
      add("no", notWords(node.text), node.line, node.no);
    } else if (node.kind === "loop") {
      add("body", "each round of " + node.text, node.line, node.body);
      add("otherwise", "when " + node.text + " ends without leaving early",
          node.line, node.otherwise);
    } else if (node.kind === "try") {
      add("body", "", node.line, node.body);
      (node.handlers || []).forEach(handler =>
        add("handlers", handler.text, handler.line, handler.body));
      add("otherwise", "when the try raised nothing", node.line, node.otherwise);
      add("always", "always, after the try", node.line, node.always);
    } else if (node.kind === "switch") {
      (node.cases || []).forEach(matchCase =>
        add("cases", "case " + matchCase.text, matchCase.line, matchCase.body));
    }
    return found;
  }

  /* How many nodes a list holds, every arm of every node counted.
   * @param nodes: the flow nodes to count, or nothing (array)
   * @return: the number of nodes at every depth (number)
   */
  function nodeCount(nodes) {
    // each node counts itself, then everything each of its arms holds
    return (nodes || []).reduce((total, node) => total + 1 +
      arms(node).reduce((inner, arm) => inner + nodeCount(arm.nodes), 0), 0);
  }

  /* ---- the rails: the steps, nested as the code nests them ---- */

  /* Walks the flow nodes and returns one rail, opening an indented rail
     under every loop, branch, try and switch, so nesting is visible
     without a single drawn line crossing another. */
  function rails(nodes) {
    let html = '<div class="ch-rail">';
    (nodes || []).forEach(node => {
      const kind = node.kind;
      if (kind === "loop" || kind === "try") {
        const mark = kind === "loop" ? "↻" : "try";
        html += head(COLOUR[kind], mark + " " + node.text, node.line);
        html += '<div class="ch-nest">' + rails(node.body) + "</div>";
        (node.handlers || []).forEach(handler => {
          html += head(COLOUR.raise, handler.text, node.line);
          html += '<div class="ch-nest">' + rails(handler.body) + "</div>";
        });
      } else if (kind === "branch") {
        html += head(COLOUR.branch, "? " + node.text, node.line);
        html += '<div class="ch-nest"><div class="ch-tag">yes</div>' +
          rails(node.yes) + "</div>";
        if (node.no && node.no.length) {
          html += '<div class="ch-nest"><div class="ch-tag">no</div>' +
            rails(node.no) + "</div>";
        }
      } else if (kind === "switch") {
        html += head(COLOUR.switch, node.text, node.line);
        (node.cases || []).forEach(branch => {
          html += '<div class="ch-nest"><div class="ch-tag">' +
            esc(branch.text) + "</div>" + rails(branch.body) + "</div>";
        });
      } else {
        html += '<div class="ch-step" style="border-left-color:' +
          COLOUR[kind] + '"><i>' + esc(node.line) + "</i>" +
          esc(node.text) + "</div>";
      }
    });
    return html + "</div>";
  }

  /* One rail head: a condition, a loop or a handler, in its own colour. */
  function head(colour, text, line) {
    return '<div class="ch-head" style="border-left-color:' + colour +
      '"><i>' + esc(line) + "</i>" + esc(text) + "</div>";
  }

  /* ---- decisions: every question, and what each answer does ---- */

  /* Collects every branch in the tree, outermost first, with the steps
     each answer leads to. */
  function decisions(nodes, found) {
    (nodes || []).forEach(node => {
      if (node.kind === "branch") {
        found.push({
          test: node.text, line: node.line,
          yes: (node.yes || []).map(child => child.text),
          no: (node.no || []).map(child => child.text),
        });
        decisions(node.yes, found);
        decisions(node.no, found);
      } else if (node.kind === "loop" || node.kind === "try") {
        decisions(node.body, found);
      } else if (node.kind === "switch") {
        (node.cases || []).forEach(branch => decisions(branch.body, found));
      }
    });
    return found;
  }

  function decisionCards(shape) {
    const found = decisions(shape.flow, []);
    if (!found.length) {
      return '<div class="ch-none">This function asks no questions: ' +
        "it runs straight through.</div>";
    }
    return '<div class="ch-cols">' + found.map(one => {
      const side = (answer, steps) =>
        '<div class="ch-side"><div class="ch-ans">' + answer + "</div>" +
        (steps.length
          ? steps.map(step => '<div class="ch-line">' + esc(step) + "</div>").join("")
          : '<div class="ch-line ch-dim">nothing — carries on</div>') + "</div>";
      return '<div class="ch-card" style="border-top-color:' + COLOUR.branch +
        '"><div class="ch-title">' + esc(one.test) +
        "<i>line " + esc(one.line) + "</i></div><div class='ch-sides'>" +
        side("yes", one.yes) + side("no", one.no) + "</div></div>";
    }).join("") + "</div>";
  }

  /* ---- loops: every loop, its rounds and its ways back ---- */

  /* The handlers in force over one arm of a node: those in force over the
   * node itself, with the node's own handlers first when the arm is a try's
   * body, the one part of a try its handlers guard.
   * @param node: the node the arm belongs to (object)
   * @param arm: one of `arms(node)` (object)
   * @param caught: the handlers in force over the node, nearest first (array)
   * @return: the handlers in force over the arm, nearest first (array)
   */
  function caughtIn(node, arm, caught) {
    return node.kind === "try" && arm.key === "body"
      ? (node.handlers || []).concat(caught) : caught;
  }

  /* The jumps and the ways out that one part of a loop's card lists, each
   * with the conditions in force between that part and it.
   * Logic: walks the given nodes through every arm. A jump acts on its
   *   nearest loop, so a nested loop's own body is walked for ways out of
   *   the function but not for jumps; that loop's else arm is walked for
   *   both, because a `break` or `continue` written there acts on the loop
   *   around it. A return or raise leaves every loop around it, wherever it
   *   sits, and each one carries the handlers in force over it.
   * @param nodes: the nodes to walk: a loop's body, or its else arm (array)
   * @param conditions: the words in force at this depth (array of string)
   * @param found: {jumps, outs}, filled in place (object)
   * @param jumps: whether a jump among these nodes is listed here (boolean)
   * @param caught: the handlers in force over these nodes, nearest first (array)
   * @return: `found` (object)
   */
  function loopOwned(nodes, conditions, found, jumps, caught) {
    (nodes || []).forEach(node => {
      if (node.kind === "jump") {
        if (jumps) found.jumps.push({ node, when: conditions });
      } else if (node.kind === "exit" || node.kind === "raise") {
        found.outs.push({ node, when: conditions, caught });
      }
      // each arm adds its words, when it has any, to the conditions in force;
      // inside a nested loop's body a jump acts on that loop, not this one
      arms(node).forEach(arm => loopOwned(arm.nodes,
        arm.words ? conditions.concat([arm.words]) : conditions, found,
        jumps && !(node.kind === "loop" && arm.key === "body"),
        caughtIn(node, arm, caught)));
    });
    return found;
  }

  /* The dim note after a row's words: its source line, then the conditions
   * in force.
   * Logic: the note opens with a space in the markup itself, because a
   *   browser joins an element's text with nothing between its parts; the
   *   row then reads "leave the loop · line 8" to a reader who copies it and
   *   to a screen reader, never "leave the loopline 8".
   * @param line: the source line the row is written on (number)
   * @param when: the conditions in force, outermost first (array of string)
   * @return: the note's markup (string)
   */
  function lineNote(line, when) {
    // "line N" first, then each condition in force, joined by a middle dot
    return ' <span class="ch-dim">· ' +
      esc(["line " + line].concat(when).join(" · ")) + "</span>";
  }

  /* One row of a loop card: what happens, its line, and when.
   * @param attribute: `data-jump="again"`-shaped marker of what the row is (string)
   * @param words: what the row says happens (string)
   * @param line: the source line it is written on (number)
   * @param when: the conditions in force, outermost first (array of string)
   * @return: the row's markup (string)
   */
  function loopRow(attribute, words, line, when) {
    // the closing space keeps a note that ends on its line number apart from
    // the next row's words in the text a browser joins
    return '<div class="ch-line" ' + attribute + ' data-line="' + esc(line) +
      '">' + esc(words) + lineNote(line, when) + " </div>";
  }

  /* What a jump's row in a loop's else arm says: the producer's own words
   * for the jump, with "the loop" made the name of the loop the jump acts
   * on, which is the loop around this one, never the one whose card this is.
   * @param node: one jump node of the else arm (object)
   * @param outer: the loop the jump acts on, or null (object)
   * @return: the row's words (string)
   */
  function elseWords(node, outer) {
    // a function replacement, so a `$` in the loop's text is never read as a pattern
    return outer ? node.text.replace(/the loop$/, () => outer.text) : node.text;
  }

  /* What the row for a way out of the function says.
   * Logic: a return leaves the function. A raise is said as raising an
   *   error and never as leaving the function, because a handler may stop
   *   it; each handler in force over it is named with its line, the
   *   nearest first.
   * @param entry: {node, caught} from `loopOwned` (object)
   * @return: the row's words (string)
   */
  function outWords(entry) {
    if (entry.node.kind === "exit") return "leaves the function: " + entry.node.text;
    // the raise's own words, then every handler that may catch it
    return "raises an error: " + entry.node.text + (entry.caught.length
      ? ", which may be caught by " + entry.caught.map(handler =>
          handler.text + " at line " + handler.line).join(" or ")
      : "");
  }

  /* The rows of one part of a loop's card: each jump, then each way out of
   * the function.
   * @param owned: {jumps, outs} from `loopOwned` (object)
   * @param jumpMark: the data attribute a jump's row carries its kind in (string)
   * @param outMark: the data attribute a way out's row carries its kind in (string)
   * @param jumpWords: what a jump's row says, given the jump node (function)
   * @return: the rows' markup (string)
   */
  function ownedRows(owned, jumpMark, outMark, jumpWords) {
    return owned.jumps.map(entry =>
      loopRow(jumpMark + '="' + esc(entry.node.jump) + '"', jumpWords(entry.node),
              entry.node.line, entry.when)).join("") +
      owned.outs.map(entry =>
        loopRow(outMark + '="' + esc(entry.node.kind) + '"', outWords(entry),
                entry.node.line, entry.when)).join("");
  }

  /* One loop's card: its header, how many steps its body holds, each jump
   * that acts on it, each way out of the function from inside its body, and
   * its else arm where it has one, with how many steps that arm holds, each
   * jump there that acts on the loop around it and each way out inside it.
   * @param loop: one loop node (object)
   * @param depth: how many loops hold this one (number)
   * @param outer: the loop a jump in this loop's else arm acts on, or null (object)
   * @param caught: the handlers in force over the loop, nearest first (array)
   * @return: the card's markup (string)
   */
  function loopCard(loop, depth, outer, caught) {
    const owned = loopOwned(loop.body, [], { jumps: [], outs: [] }, true, caught);
    const steps = nodeCount(loop.body);
    // the card carries the loop's line, its depth and how many steps its body
    // holds as data, is indented 18 pixels for each loop that holds it, and
    // opens with its title and that count, said as a count of what is written;
    // every part of the card closes on a space, so in the text a browser joins
    // no part's last word or line number runs into the next part's first word
    let html = '<div class="ch-card ch-loop" data-loop-line="' + esc(loop.line) +
      '" data-depth="' + depth + '" data-body-steps="' + steps +
      '" style="border-top-color:' + COLOUR.loop + ";margin-left:" +
      depth * 18 + 'px"><div class="ch-title">' + esc("↻ " + loop.text) +
      " <i>line " + esc(loop.line) + "</i> </div>" +
      '<div class="ch-line">its body holds ' + countNoun(steps, "step", "steps") +
      ", nested ones included </div>";
    html += ownedRows(owned, "data-jump", "data-out", node => node.text);
    if (loop.otherwise && loop.otherwise.length) {
      // the else arm's words and how many steps it holds, then its own rows,
      // walked the way the body is; a jump listed there acts on the loop
      // around this one, so its row names that loop
      const otherwise = loopOwned(loop.otherwise, [], { jumps: [], outs: [] }, true, caught);
      const held = nodeCount(loop.otherwise);
      html += '<div class="ch-ans">when the loop ends without leaving early </div>' +
        '<div class="ch-line" data-else-steps="' + held + '">this part holds ' +
        countNoun(held, "step", "steps") + ", nested ones included </div>" +
        ownedRows(otherwise, "data-else", "data-else", node => elseWords(node, outer));
    }
    return html + "</div>";
  }

  /* Every loop of a function as one flat run of cards, outermost first and
   * each nested loop indented under the loop that holds it.
   * Logic: a jump acts on the nearest loop whose rounds it runs in. A loop's
   *   body runs in its rounds, so the loop is the one a jump inside it acts
   *   on; its else arm runs after the rounds are over, so a jump there acts
   *   on the loop around it, as the arms of every other node do.
   * @param nodes: the nodes to search (array)
   * @param depth: how many loops hold these nodes (number)
   * @param cards: the cards so far, filled in place (array of string)
   * @param outer: the loop a jump among these nodes acts on, or null (object)
   * @param caught: the handlers in force over these nodes, nearest first (array)
   * @return: `cards` (array of string)
   */
  function loopCards(nodes, depth, cards, outer, caught) {
    (nodes || []).forEach(node => {
      if (node.kind === "loop") cards.push(loopCard(node, depth, outer, caught));
      const innerDepth = node.kind === "loop" ? depth + 1 : depth;
      arms(node).forEach(arm => loopCards(arm.nodes, innerDepth, cards,
        node.kind === "loop" && arm.key === "body" ? node : outer,
        caughtIn(node, arm, caught)));
    });
    return cards;
  }

  /* The loops the chart never draws: the producer records the loop statements
     of the function's own body, so a comprehension's loop and a loop written
     inside a function or class the function defines have no card. */
  const LOOPS_LEFT_OUT =
    "a loop inside a comprehension, or inside a function or class this one defines";

  /* One function's loops chart, or the sentence that its own body has no loop.
   * Logic: the sentence speaks of the function's own body, because a loop
   *   written inside a definition the function holds is in the function's
   *   text though not in the body the producer reads; it names what is left
   *   out, so a reader who sees a loop there is told why it has no card. A
   *   chart with cards says the same once under them, so a function with a
   *   loop statement and a comprehension does not read as drawing both.
   * @param shape: one function's shape row (object)
   * @return: the chart's markup (string)
   */
  function loopsChart(shape) {
    const cards = loopCards(shape.flow, 0, [], null, []);
    if (!cards.length) {
      return '<div class="ch-none">' + esc("This function's own body has no for or " +
        "while statement; " + LOOPS_LEFT_OUT + ", is not counted here.") + "</div>";
    }
    // the cards, then the one line saying which loops have none, which opens
    // with the shared phrase, its first letter made a capital
    const leftOut = LOOPS_LEFT_OUT.charAt(0).toUpperCase() + LOOPS_LEFT_OUT.slice(1);
    return '<div class="ch-loops">' + cards.join("") + "</div>" +
      '<div class="ch-loops-note">' + esc(leftOut + ", is not drawn here.") + "</div>";
  }

  /* ---- ways out: every ending, and what must hold to reach it ---- */

  /* Walks the tree carrying the conditions in force, and records each
     exit, raise and jump with the conditions collected on the way. */
  function waysOut(nodes, conditions, found) {
    (nodes || []).forEach(node => {
      if (node.kind === "branch") {
        waysOut(node.yes, conditions.concat([node.text]), found);
        waysOut(node.no, conditions.concat([notWords(node.text)]), found);
      } else if (node.kind === "loop" || node.kind === "try") {
        waysOut(node.body, conditions.concat([node.text]), found);
      } else if (node.kind === "switch") {
        (node.cases || []).forEach(branch =>
          waysOut(branch.body, conditions.concat([branch.text]), found));
      } else if (node.kind === "exit" || node.kind === "raise" ||
                 node.kind === "jump") {
        found.push({ out: node.text, kind: node.kind, line: node.line,
                     when: conditions.slice() });
      }
    });
    return found;
  }

  function waysOutCards(shape) {
    const found = waysOut(shape.flow, [], []);
    if (!found.length) {
      return '<div class="ch-none">This function records no way out: ' +
        "it ends when its last step does.</div>";
    }
    return '<div class="ch-cols">' + found.map(way =>
      '<div class="ch-card" style="border-top-color:' + COLOUR[way.kind] +
      '"><div class="ch-title">' + esc(way.out) + "<i>line " +
      esc(way.line) + "</i></div>" +
      (way.when.length
        ? way.when.map(when => '<div class="ch-line">' + esc(when) + "</div>").join("")
        : '<div class="ch-line ch-dim">always</div>') + "</div>"
    ).join("") + "</div>";
  }

  /* ---- values: where each one is set, read, and whether it leaves ---- */

  function valueRows(shape) {
    const rows = shape.values || [];
    if (!rows.length) {
      return '<div class="ch-none">This function names no values of its own.</div>';
    }
    return '<table class="ch-grid"><thead><tr><th>value</th><th>set at</th>' +
      "<th>read at</th><th>then</th></tr></thead><tbody>" +
      rows.map(row =>
        "<tr><td class='ch-mono' style='border-left-color:" + COLOUR.data +
        "'>" + esc(row.name) + "</td><td>" + esc((row.set || []).join(", ")) +
        "</td><td>" + esc((row.read || []).join(", ") || "—") + "</td><td>" +
        (row.leaves
          ? "<b style='color:" + COLOUR.exit + "'>leaves the function</b>"
          : "<span class='ch-dim'>stays inside</span>") + "</td></tr>"
      ).join("") + "</tbody></table>";
  }

  /* ---- calls out: what it reaches, how often, on which lines ---- */

  function callChips(shape) {
    const calls = shape.calls || [];
    if (!calls.length) {
      return '<div class="ch-none">This function calls nothing.</div>';
    }
    // every call of one name gathered, so a name shows once with its lines;
    // the word before the list of lines follows how many numbers it holds
    const byName = {};
    calls.forEach(call => {
      (byName[call.name] = byName[call.name] || []).push(call.line);
    });
    return '<div class="ch-chips">' + Object.keys(byName).sort().map(name =>
      '<span class="ch-chip" style="border-left-color:' + COLOUR.call + '">' +
      esc(name) + "<i>" + countNoun(byName[name].length, "call", "calls") +
      countWord(byName[name].length, " · line ", " · lines ") +
      esc(byName[name].join(", ")) + "</i></span>"
    ).join("") + "</div>";
  }

  /* ---- shape: the counts a reader can check ---- */

  /* What each of the six counts counts, as the producer measures them, said
     once under the bars: "branches 0" over a function whose only choice is
     a match statement is then read as what it is. Depth is named by the
     source's indentation, not by the nesting of the steps, because the Steps
     chart draws each elif inside the no answer before it and so nests an elif
     chain deeper than its depth; the last clause says so. */
  const SHAPE_NOTE =
    "Each count reads this function's own body, leaving out its docstring and the " +
    "bodies of functions and classes it defines: statements counts each statement, " +
    "a function or class defined inside as one; branches counts if and elif " +
    "statements, not a match statement or a conditional expression; loops counts " +
    "for, async for and while statements, not a loop inside a comprehension; exits " +
    "counts return statements; raises counts raise statements; depth counts the " +
    "levels of indentation the source is written at: 0 for a body with no step, 1 for " +
    "a body with no nesting, and one more for each block written inside another, " +
    "though an elif, a with block and the case line of a match add none; the Steps " +
    "chart draws an elif inside the no answer of the question before it.";

  /* One function's six counts as bars, then the sentence saying what each
   * count counts.
   * Logic: each row is the count's name, its bar and its number, a space
   *   between each and a space closing the row, because a browser joins an
   *   element's text with nothing between its parts and the chart would
   *   otherwise read "statements20" or "20branches". The
   *   largest number the row holds sets the bar scale, so the bars compare
   *   within this function alone. A count the row does not hold as a number
   *   reads "not recorded" and draws no bar, since a 0 or a bar of any width
   *   would state a value the scan never wrote.
   * @param shape: one function's shape row (object)
   * @return: the chart's markup (string)
   */
  function shapeBars(shape) {
    const counts = shape.counts || {};
    const order = [["statements", "step"], ["branches", "branch"],
                   ["loops", "loop"], ["exits", "exit"],
                   ["raises", "raise"], ["depth", "data"]];
    // each count as the row holds it, or null where it holds no number
    const values = order.map(pair =>
      Number.isFinite(counts[pair[0]]) ? counts[pair[0]] : null);
    // the largest count sets the bar scale, so the bars compare within
    // this function rather than against an arbitrary maximum
    const biggest = Math.max.apply(null, values.map(value => value || 0)) || 1;
    return '<div class="ch-bars">' + order.map((pair, at) => {
      const value = values[at];
      if (value === null) {
        return '<div class="ch-bar-row"><span class="ch-bar-name">' + pair[0] +
          '</span> <span class="ch-dim">not recorded</span> </div>';
      }
      const width = Math.max(4, Math.round(value / biggest * 170));
      // the count's name, its bar and its number, a space between each and
      // one closing the row
      return '<div class="ch-bar-row"><span class="ch-bar-name">' + pair[0] +
        '</span> <span class="ch-bar" style="width:' + width + "px;background:" +
        COLOUR[pair[1]] + '"></span> <b>' + value + "</b> </div>";
    }).join("") + '</div><div class="ch-bars-note">' + esc(SHAPE_NOTE) + "</div>";
  }

  /* ---- the flowchart: the whole function, with every way back ---- */

  /* The drawing's own geometry. A box is sized to the label it holds --
     never the other way round -- so a label cannot spill past the shape
     around it; only past the widest box the drawing allows does a label
     get cut, and then by the pane's own fit(). A box drawn at one fixed
     width would let long lines run out of both sides. */
  const FC = {
    pad: 16, minW: 200, maxW: 520, boxH: 44, gap: 26,
    diamondH: 58, colGap: 40, font: 12, lineFont: 9.5, margin: 24,
  };

  /* How wide a string draws, and how much of it a given width can show.

     ⚠ graph.js declares the same three helpers (charAdvance, textW and
     fit). The flowchart keeps its own, ch-prefixed, with deliberately the
     same advance constants, so the two cannot disagree about a width. */
  function chAdvance(fontPx, mono) {
    return fontPx * (mono ? 0.60 : 0.52);
  }

  function chTextW(text, fontPx, mono) {
    return String(text).length * chAdvance(fontPx, mono);
  }

  function chFit(text, maxPx, fontPx, mono) {
    const room = Math.max(3, Math.floor(maxPx / chAdvance(fontPx, mono)));
    const str = String(text);
    return str.length <= room ? str : str.slice(0, room - 1) + "…";
  }

  /* The room a line number takes at the box's left, including the space
     that keeps it off the label. A box with no number reserves nothing. */
  function gutter(line) {
    return (line === undefined || line === null || line === "")
      ? 0
      : chTextW(line, FC.lineFont, true) + 8;
  }

  /* How wide a box must be to hold its own label AND its line number,
     within the bounds. The number and the label share one budget: drawn
     against separate constants they would overlap, the number running
     into the first characters of the text beside it. */
  function boxWidth(text, line) {
    return Math.max(FC.minW,
                    Math.min(FC.maxW, chTextW(text, FC.font, true)
                             + gutter(line) + 2 * FC.pad));
  }

  /* The label a box of that width can actually show, after the number. */
  function boxLabel(text, width, line) {
    return chFit(text, width - gutter(line) - 2 * FC.pad, FC.font, true);
  }

  /* The room a list of nodes needs, in width and height. Measured before
     anything is drawn, because a branch cannot be placed until both its
     sides are known and a frame cannot be sized until its body is. */
  function measure(nodes) {
    let width = FC.minW, height = 0;
    (nodes || []).forEach(node => {
      if (node.kind === "branch") {
        const yes = measure(node.yes), no = measure(node.no);
        width = Math.max(width, yes.w + FC.colGap + no.w,
                         boxWidth(node.text, node.line));
        height += FC.diamondH + FC.gap + Math.max(yes.h, no.h) + FC.gap;
      } else if (node.kind === "loop" || node.kind === "try") {
        const body = measure(node.body);
        width = Math.max(width, body.w + 54, boxWidth(node.text, node.line));
        height += FC.diamondH + FC.gap + body.h + FC.gap + 18;
      } else {
        width = Math.max(width, boxWidth(node.text, node.line));
        height += FC.boxH + FC.gap;
      }
    });
    return {w: width, h: height};
  }

  function fcBox(x, y, text, kind, line) {
    const colour = COLOUR[kind] || COLOUR.step;
    const width = boxWidth(text, line), left = x - width / 2;
    const radius = kind === "exit" ? 20 : 5;
    // the label starts AFTER the number's own room, never at a constant
    const textX = left + FC.pad + gutter(line);
    // each rect says what it IS: a step's own box, and the colour stripe
    // down its left edge. They share a height, so without the names a
    // reader of this markup -- or a pin over it -- cannot tell a 4px
    // stripe from a box and will measure one as the other.
    return '<rect class="bx" x="' + left + '" y="' + y + '" width="' + width +
      '" height="' + FC.boxH + '" rx="' + radius + '" fill="var(--panel)" ' +
      'stroke="' + colour + '" stroke-width="1.4"/>' +
      '<rect class="bx-edge" x="' + left + '" y="' + y + '" width="4" height="' +
      FC.boxH + '" rx="2" fill="' + colour + '"/>' +
      '<text x="' + textX + '" y="' + (y + FC.boxH / 2 + 4) +
      '" class="t">' + esc(boxLabel(text, width, line)) + "</text>" +
      '<text x="' + (left + 8) + '" y="' + (y + FC.boxH / 2 + 4) +
      '" class="ln">' + esc(line === undefined || line === null ? "" : line) +
      "</text>";
  }

  function fcDiamond(x, y, text, colour, line) {
    const half = FC.diamondH / 2;
    const reach = Math.max(120, chTextW(text, FC.font, true) / 2 + 30);
    const points = [x, y, x + reach, y + half, x, y + FC.diamondH,
                    x - reach, y + half].join(" ");
    // a decision carries its line number like every other step: a reader
    // who meets a question on the drawing must be able to find it in the
    // file, so a diamond is numbered just as a box is
    const number = (line === undefined || line === null || line === "")
      ? ""
      // far enough in from the left vertex that the number sits INSIDE the
      // diamond rather than on its edge: at the vertex the shape is a
      // point, and a number drawn there reads as crossing the outline
      : '<text x="' + (x - reach + 16) + '" y="' + (y + half + 4) +
        '" class="ln">' + esc(line) + "</text>";
    return '<polygon points="' + points + '" fill="var(--panel)" stroke="' +
      colour + '" stroke-width="1.4"/><text x="' + x + '" y="' +
      (y + half + 4) + '" class="t" text-anchor="middle">' +
      esc(chFit(text, 2 * reach - 20, FC.font, true)) + "</text>" + number;
  }

  function fcEdge(x1, y1, x2, y2, label) {
    const line = x1 === x2
      ? '<line x1="' + x1 + '" y1="' + y1 + '" x2="' + x2 + '" y2="' + y2 +
        '" class="e" marker-end="url(#fc-a)"/>'
      : '<path d="M ' + x1 + " " + y1 + " L " + x1 + " " + ((y1 + y2) / 2) +
        " L " + x2 + " " + ((y1 + y2) / 2) + " L " + x2 + " " + y2 +
        '" class="e" fill="none" marker-end="url(#fc-a)"/>';
    if (!label) return line;
    return line + '<text x="' + ((x1 + x2) / 2 + 6) + '" y="' +
      ((y1 + y2) / 2 - 4) + '" class="l">' + esc(label) + "</text>";
  }

  /* Draws one list of nodes downward from (x, y); returns the next free y.
     Every branch REJOINS: both its sides run back to one continuation
     point, and the side that carries no steps still draws its labelled
     way there -- a decision drawn with one answer reads as though the
     other had never been considered. */
  function fcFlow(nodes, x, y, out) {
    (nodes || []).forEach(node => {
      if (node.kind === "branch") {
        out.push(fcDiamond(x, y, node.text, COLOUR.branch, node.line));
        const yes = measure(node.yes), no = measure(node.no);
        const yesX = x - (FC.colGap + no.w) / 2;
        const noX = x + (FC.colGap + yes.w) / 2;
        const top = y + FC.diamondH + FC.gap;
        const bottom = top + Math.max(yes.h, no.h);
        out.push(fcEdge(x - 40, y + FC.diamondH / 2, yesX, top, "yes"));
        out.push(fcEdge(x + 40, y + FC.diamondH / 2, noX, top, "no"));
        fcFlow(node.yes, yesX, top, out);
        fcFlow(node.no, noX, top, out);
        // both sides meet again: the join is drawn, so a reader can see
        // where the two answers stop being different
        out.push(fcEdge(yesX, bottom, x, bottom + FC.gap / 2, ""));
        out.push(fcEdge(noX, bottom, x, bottom + FC.gap / 2, ""));
        y = bottom + FC.gap;
      } else if (node.kind === "loop" || node.kind === "try") {
        const colour = COLOUR[node.kind] || COLOUR.loop;
        const body = measure(node.body);
        out.push(fcDiamond(x, y, node.text, colour, node.line));
        const top = y + FC.diamondH + FC.gap;
        const frameLeft = x - body.w / 2 - 20;
        out.push('<rect x="' + frameLeft + '" y="' + (top - 10) +
                 '" width="' + (body.w + 40) + '" height="' + (body.h + 10) +
                 '" rx="8" fill="none" class="fr" stroke="' + colour +
                 '" stroke-dasharray="4 4" opacity=".5"/>');
        out.push(fcEdge(x, y + FC.diamondH, x, top, "each time"));
        fcFlow(node.body, x, top, out);
        const bottom = top + body.h;
        if (node.kind === "loop") {
          // the way back runs OUTSIDE the frame, and its word sits clear
          // of the frame's own line: drawn on it, the two read as one mark
          const backX = frameLeft - 22;
          out.push('<path d="M ' + x + " " + bottom + " L " + backX + " " +
                   bottom + " L " + backX + " " + (y + FC.diamondH / 2) +
                   '" class="e back" fill="none" marker-end="url(#fc-a)"/>');
          out.push('<text x="' + (backX - 10) + '" y="' +
                   ((bottom + y) / 2) + '" class="l">again</text>');
        }
        y = bottom + FC.gap + 18;
      } else {
        out.push(fcBox(x, y, node.text, node.kind, node.line));
        y += FC.boxH + FC.gap;
      }
    });
    return y;
  }

  /* The whole function as one drawing, measured before it is placed. */
  function flowchart(shape) {
    const nodes = shape.flow || [];
    if (!nodes.length) {
      return '<div class="ch-none">This scan recorded no steps for this ' +
        "function.</div>";
    }
    const room = measure(nodes);
    // the back edge runs to the left of the widest frame, and a branch's
    // own label sits outside its column: the margin carries both
    const width = room.w + 2 * FC.margin + 80;
    const out = [fcBox(width / 2, 10, "start", "step", "")];
    const endY = fcFlow(nodes, width / 2, 10 + FC.boxH + FC.gap, out);
    const height = endY + FC.margin;
    // the box is the drawing's own size; the stylesheet shrinks it to a
    // narrower panel with its height following, so no blank band opens
    return '<svg class="ch-flow" viewBox="0 0 ' + width + " " + height +
      '" width="' + width + '" height="' + height + '">' +
      '<defs><marker id="fc-a" markerWidth="9" markerHeight="9" refX="8" ' +
      'refY="3" orient="auto"><path d="M0,0 L0,6 L9,3 z" fill="var(--dim)"/>' +
      "</marker></defs>" + out.join("") + "</svg>";
  }

  /* ---- the public surface ---- */

  const KINDS = [
    { key: "flow", label: "Flowchart", note: "the whole function, with every way back and out" },
    { key: "rails", label: "Steps", note: "the steps, nested as the code nests them" },
    { key: "decisions", label: "Decisions", note: "every question, and what each answer does" },
    { key: "loops", label: "Loops", note: "each for and while statement of this function's own body, what its body holds, and its ways back and out" },
    { key: "ways", label: "Ways out", note: "every way it can end, and what must hold" },
    { key: "values", label: "Values", note: "where each value is set, read, and whether it leaves" },
    { key: "calls", label: "Calls out", note: "what it reaches, how often, on which lines" },
    { key: "shape", label: "Shape", note: "the counts a reader can check" },
  ];

  const DRAW = {
    flow: flowchart,
    rails: shape => rails(shape.flow),
    decisions: decisionCards,
    loops: loopsChart,
    ways: waysOutCards,
    values: valueRows,
    calls: callChips,
    shape: shapeBars,
  };

  return {
    kinds() { return KINDS.slice(); },

    /* One chart's markup for one function's recorded shape. A shape the
       run could not record (a lane that reads no structure, or a function
       past the recorded bound) is said in words rather than drawn. */
    draw(kind, shape) {
      if (!shape) {
        return '<div class="ch-none">This scan recorded no structure for ' +
          "this function.</div>";
      }
      if (shape.over_bound) {
        return '<div class="ch-none">This function is larger than the ' +
          "structure this scan records, so it is not drawn.</div>";
      }
      const draw = DRAW[kind];
      return draw ? draw(shape) : "";
    },

    /* The key every chart is read with, drawn once above them. */
    legend() {
      // NAMED, NOT DESCRIBED: a key names the kinds it marks, so each entry
      // is the kind's own name with no article in front of it. "a step"
      // reads as a sentence begun and abandoned; "Step" is a label.
      const entries = [["step", "Step"], ["branch", "Decision"],
                       ["loop", "Loop"], ["call", "Call out"],
                       ["exit", "Way out"], ["raise", "Error path"],
                       ["data", "Value"]];
      return '<div class="ch-legend">' + entries.map(pair =>
        '<span class="ch-key"><i style="background:' + COLOUR[pair[0]] +
        '"></i>' + pair[1] + "</span>").join("") + "</div>";
    },
  };
})();
