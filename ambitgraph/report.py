"""The Ratify surface — ratification rendered as a SCREEN.

Design constraint: no loose report pages — this module emits no standalone
HTML file; it provides `ratify_screen(...)` (the ratification content, ID-
scoped per run via `slug`) plus RATIFY_CSS / RATIFY_JS for the Cockpit shell
to compose. The ratification contract holds in full: zero-context explainer with
examples from THIS scan, suggestion + one-sentence rationale per queue item
(default ruling stays defer), Discuss = copy a self-contained prompt,
leverage sort + client toggles, sticky progress, per-cluster four-step safety
plan, fear-language rules.

Every string that originated in the scanned repository or an LLM result is
HTML-escaped: a scanned repo could carry <script> in an evidence line, and
this file gets opened in the reader's own browser. Zero external requests.
"""
import re
from collections import Counter
from .duplication import distinct_sites, is_same_site
from .explain import count_word
from .html_safe import esc, script_json


# ── The page-weight budget. These three per-run lists would otherwise grow
# the self-contained page without bound. They cap
# biggest/highest-leverage first, so the cut is always the long tail, and
# every cut states its exact count and where the rest lives. The accept-all
# ARTIFACT is never capped — the open-channel island carries every open item
# regardless of what was drawn — and `ambit cockpit --depth full` draws
# everything.
_BULK_GROUPS_CAP = 100      # groups drawn per run
_QUEUE_CAP = 40             # flagged units drawn per run, leverage-sorted
_MEMBERS_CAP = 8            # anchors drawn inside one group's member fold


def count_phrase(pairs, bold: bool = True) -> str:
    """Join "N thing(s)" phrases, DROPPING every zero.

    A count of nothing is not said: "5 flagged units and 0 bulk groups"
    reads as a finding about zero. One shared builder serves both notes
    that join counts (the superseded note and the accept-all note).
    `pairs` = [(n, singular), ...]. Returns "" when every count is zero."""
    parts = []
    for n, singular in pairs:
        if not n:
            continue
        txt = f'{n} {count_word(n, singular, f"{singular}s")}'
        parts.append(f"<b>{txt}</b>" if bold else txt)
    return " and ".join(parts)


def judged_tag(jump: bool = False, def_slug: str | None = None) -> str:
    """The fourth method word. A `parent` edge is an LLM's judgement about
    shape — recorded by the roles stage "when the code makes it visible" —
    and none of the existing three words fits it honestly: no instrument
    MEASURED it, no formula MODELED it, no human ASSUMED it. The tag says so
    wherever the edge renders, with its meaning on hover and, where `jump`
    is set, a keyboard/touch path to the screen's glossary — hover alone is
    invisible on touch and in a screenshot.
    ONE emitter on purpose: shell.py imports this, so the pill can never
    drift between the Scans panel and the Ratify card.

    `def_slug`: on the Ratify surface there is no screen glossary to jump
    to, so the pill jumps to the run's own explainer definition instead —
    the `.term` mechanism, which already carries the Enter/Space keyboard
    path. A hover-only tooltip is invisible on touch and in a screenshot,
    so a keyboard/touch path is required."""
    tip = ("an assistant read the code and wrote down its judgement - "
           "nobody measured this; the scan has no instrument for "
           "includes, calls, or uses")
    j = ' data-goto-glossary tabindex="0" role="link"' if jump else ""
    cls = "method judged"
    if def_slug is not None:
        cls += " term"
        j = (f' data-def="#{_def_id("def-judged", def_slug)}" '
             f'tabindex="0" role="link"')
    return f'<span class="{cls}" title="{tip}"{j}>JUDGED</span>'


def delegates_line(parent: str, known: set | None,
                   def_slug: str | None = None) -> str:
    """The one sentence a unit that delegates carries. `known` is the
    scan's own anchor set: an exact-text match is the only join the page
    makes (a guessed match would assert a mapping the scan never proved),
    and when the named delegate is not a mapped unit the line says so
    instead of linking to nothing. `known=None` means the caller cannot
    tell — then the line claims nothing about mapping either way."""
    suffix = ""
    if known is not None and parent not in known:
        suffix = ' · <b>not mapped as a unit in this scan</b>'
    return (f'<div class="deleg">delegates to <code>{esc(parent)}</code> '
            f'{judged_tag(def_slug=def_slug)} &mdash; the '
            f'classifier&#39;s read of this unit&#39;s shape{suffix}</div>')


def queue_units(units: list):
    """Split units into bulk-acceptable groups and the ambiguous queue.
    A unit needs a human ruling when any signal is weak; everything else
    groups by (structural family, role, declared family) for one-click
    acceptance."""
    bulk_map, bulk_order, queue = {}, [], []
    for u in units:
        why = []
        if u.get("role") == "unclear":
            why.append("role unclear")
        elif (u.get("confidence") or "low") == "low":
            why.append("low role confidence")
        if (u.get("family_structural") or "unassigned") == "unassigned":
            why.append("no structural family")
        if u.get("family_declared_confidence", "") == "low":
            why.append("low vocabulary confidence")
        if why:
            queue.append({**u, "why": ", ".join(why)})
            continue
        key = (u.get("family_structural", ""), u.get("role", ""),
               u.get("family_declared", ""))
        if key not in bulk_map:
            bulk_map[key] = []
            bulk_order.append(key)
        bulk_map[key].append(u)
    bulk = [{"key": k, "count": len(bulk_map[k]), "members": bulk_map[k]}
            for k in bulk_order]
    bulk.sort(key=lambda g: (-g["count"], g["key"]))
    queue.sort(key=lambda q: q["anchor"])
    return bulk, queue


def leverage_sort(queue: list, units: list, duplication: dict):
    """Decision leverage, never internal order:
    duplicate-cluster members first (biggest cluster first — rulings there pay
    off N times), then low-confidence structure-owner calls (they shape the
    map most), then the rest grouped by family (biggest family first),
    file-path A-Z inside every group. Returns (sorted queue, anchor->cluster)."""
    cluster_of = {}
    for c in (duplication or {}).get("clusters") or []:
        if is_same_site(c) or c.get("residue_of"):
            # a phantom must never outrank real duplicates — and neither
            # may a landed consolidation's wrapper residue
            continue
        for m in c.get("members") or []:
            cluster_of[m["anchor"]] = c
    fam_size = Counter(u.get("family_structural") or "" for u in units)

    def key(q):
        c = cluster_of.get(q["anchor"])
        if c is not None:
            # a RENUMBERED cluster mints a fresh — therefore HIGH — id, so
            # on "biggest cluster, then id" alone it would sort LAST among
            # equal sizes and fall off the far side of the queue-render cap:
            # the one card that has to say "your old ruling did not carry"
            # would be the one card the page does not draw, on exactly the
            # runs big enough to need it. It leads its tier instead, which is also
            # where leverage actually puts it: it is the card a human is
            # likeliest to mis-rule from memory.
            return (0, 0 if c.get("succeeds") else 1,
                    -c["size"], c["id"], q.get("file", ""), q["anchor"])
        if q.get("role") == "structure_owner":
            return (1, 0, 0, "", q.get("file", ""), q["anchor"])
        fam = q.get("family_structural") or ""
        return (2, 0, -fam_size[fam], fam, q.get("file", ""), q["anchor"])

    return sorted(queue, key=key), cluster_of


RATIFY_CSS = """
.chips{margin:18px 0;gap:12px;grid-template:none / repeat(auto-fit,minmax(152px,1fr));display:grid}
.chip{background:var(--card);border-radius:12px;border:1px solid var(--line);box-shadow:none;padding:13px 16px}
.chip>b{color:var(--ink);font-variant-numeric:tabular-nums;line-height:1.2;font-weight:500;font-size:24.5px;margin:0;display:block}
.chip>span{color:var(--dim);text-transform:uppercase;letter-spacing:.05em;line-height:2.05;font-weight:500;font-size:11px;margin:0;display:block}
.chip .term{letter-spacing:inherit;font-size:inherit}
.chip b span{color:var(--dim);font-weight:500;font-size:11px}
.chip .method{text-transform:inherit;letter-spacing:inherit;line-height:inherit;font-size:11px}
.count,.members .empty,.card .drift,.appendix,.nocarry{color:var(--dim)}
.term{cursor:help}
.term:not(.method){color:inherit;border-bottom:1px dotted var(--accent-dark)}
.members{padding-left:20px;list-style:none}
ul.members{margin-bottom:0}
.card .members{margin-bottom:2px;margin-top:6px}
.safety-lead{color:var(--dim);line-height:1.5;font-size:13px;margin:9px 0 2px}
.safety{color:var(--soft);background:var(--card2);line-height:1.6;font-size:13px;border-radius:8px;border:1px solid var(--line-soft)}
.safety li{line-height:19px;margin-bottom:2px;margin-top:2px}
.safety-fold{margin-top:7px}
.safety-fold>summary{cursor:pointer;font-weight:400;font-size:13px;padding:0 0 1px}
details.explainer{background:var(--card);border-radius:12px;border:1px solid var(--line);box-shadow:var(--panel-shadow);padding:13px 18px;margin:16px 0}
details.explainer>summary{cursor:pointer;color:var(--ink);font-weight:500;font-size:16px;padding:2px 0;margin-bottom:6px}
details.explainer[open]>summary{margin-bottom:22px}
details.explainer dl{margin:0 0 14px}
details.explainer .hl-target{transition:background .4s;border-radius:0;padding:0;margin:0 0 12px;display:block}
details.explainer .hl-target.hl{background:var(--hl)}
details.explainer dt{color:var(--ink);font-weight:500;margin:0}
details.explainer dd{color:var(--soft);line-height:1.5;margin:2px 0 0}
details.explainer .ex{color:var(--dim);font-style:italic}
.queuebar{color:var(--soft);background:var(--card);border-radius:10px;border:1px solid var(--line);border-left:3px solid var(--accent);box-shadow:none;padding:11px 16px;margin:14px 0}
.progressbar{color:var(--ink);background:var(--card);border-radius:10px;border:1px solid var(--line);box-shadow:var(--panel-shadow);padding:9px 14px;margin:10px 0 18px;gap:14px;flex-wrap:wrap;align-items:center;display:flex;position:sticky;top:0;z-index:3}
.next-unruled,.sortctl button{cursor:pointer;color:var(--soft);background:var(--card2);line-height:1.2;font-size:13px;border-radius:999px;border:1px solid var(--line);padding:4px 12px;display:inline}
.sortctl{color:var(--dim);font-size:13px;margin-left:auto;gap:6px;flex-wrap:wrap;align-items:center;display:inline-flex}
.sortctl button.on{color:var(--navy);background:var(--accent);font-weight:500;border-color:var(--accent)}
[data-ratify] .card,.qcard{background:var(--card);border-radius:12px;border:1px solid var(--line);padding:12px 16px;margin:0 0 10px}
[data-ratify] .card{box-shadow:none}
.qcard{box-shadow:var(--panel-shadow)}
.qcard:hover{box-shadow:var(--panel-shadow),var(--panel-shadow)}
.qcard.done,.qcard.done:hover{opacity:.6;box-shadow:none}
.card .hd,.qcard .hd{gap:12px;flex-wrap:wrap;align-items:center;display:flex}
.card .hd b{color:var(--ink);font-size:15px}
.qcard .prop{color:var(--dim);font-size:13px}
.qcard .why{color:var(--warn);font-size:13px}
.qcard .suggest{color:var(--soft);background:linear-gradient(to right,var(--warn-grad-a),var(--tint-warn));font-size:13.5px;border-radius:8px;border:1px solid var(--tint-warn-line);padding:8px 12px;margin:10px 0 6px}
.qcard .suggest b{color:var(--warn-text)}
.qcard .suggest.none{color:var(--dim);background:var(--card);border:1px dashed var(--line)}
.qcard .evid{color:var(--dim);line-height:1.5;font-size:13.5px;margin:4px 0}
.qcard .deleg{color:var(--soft);line-height:1.6;font-size:13px;margin:7px 0 5px}
.qcard .succ-note{color:var(--soft);background:var(--card2);line-height:1.5;font-size:13px;border-radius:10px;border:1px solid var(--line-soft);border-left:3px solid var(--line);padding:8px 12px;margin:8px 0 6px}
.qcard .rule{margin-top:8px;gap:8px;flex-wrap:wrap;align-items:center;display:flex}
label.r{margin-right:14px;white-space:nowrap;display:inline-block}
.qcard .rule label.r{color:var(--ink);font-size:15px}
.qcard .discuss{cursor:pointer;color:var(--soft);background:var(--card2);line-height:1.15;font-size:13px;border-radius:999px;border:1px solid var(--line);padding:4px 12px;margin-left:auto}
.qcard .discuss:hover{color:var(--accent-dark);border-color:var(--accent)}
.qcard.done .suggest,.qcard.done .evid,.qcard.done .deleg,.qcard.done .discuss,.qcard.done .safety{display:none}
.card .ruledby{color:var(--dim);font-size:12.5px}
button.dl{cursor:pointer;color:var(--navy-ink);background:var(--navy);font-weight:500;font-size:14px;border-radius:8px;border:1px solid var(--navy);padding:9px 17px;margin:16px 0;display:inline-flex}
button.dl:hover{background:var(--navy-hover);border-color:var(--navy-hover)}
.chips[hidden],.chip>b[hidden],.chip>span[hidden],details.explainer .hl-target[hidden],.progressbar[hidden],.next-unruled[hidden],.sortctl button[hidden],.sortctl[hidden],.card .hd[hidden],.qcard .hd[hidden],.qcard .rule[hidden],label.r[hidden],button.dl[hidden]{display:none}
"""

# Binds per ratify root, so many runs coexist in one shell. Ordinal compares
# only — a locale-dependent compare would make the file sort depend on locale.
RATIFY_JS = """
;(function () {
var RUN_ATTR = 'data-ratify';
var QUEUE_SEL = '.queue';
var CARD_SEL = '.qcard';
var RADIO_SEL = 'input[type=radio]';
var DONE_CLASS = 'done';
var LIT_CLASS = 'hl';
var CLICK = 'click';
var FILE_STEM = 'rulings';
var COPIED_TEXT = 'copied — paste it in any LLM chat';
var CONFIDENCE_PLACE = { low: 0, medium: 1, high: 2, '': 3 };
function findAll(scopeEl, selector) {
  return Array.prototype.slice.call(scopeEl.querySelectorAll(selector));
}
function listen(el, type, handler) {
  if (el) el.addEventListener(type, handler);
}
function makeEl(tag) {
  return document.createElement(tag);
}
function scrollToMiddle(el) {
  el.scrollIntoView({ block: 'center', behavior: 'smooth' });
}
function saveJson(data, fileName) {
  var jsonText = JSON.stringify(data, null, 1);
  var fileBlob = new Blob([jsonText], { type: 'application/json' });
  var link = makeEl('a');
  link.href = URL.createObjectURL(fileBlob);
  link.download = fileName;
  link.click();
  URL.revokeObjectURL(link.href);
}
function ordinal(first, second) {
  return first < second ? -1 : first > second ? 1 : 0;
}
function rankGap(leftCard, rightCard) {
  return leftCard.dataset.rank - rightCard.dataset.rank;
}
function byField(fieldName, places) {
  return function (leftCard, rightCard) {
    var left = leftCard.dataset[fieldName];
    var right = rightCard.dataset[fieldName];
    var gap = places ? places[left] - places[right] : ordinal(left, right);
    return gap ? gap : rankGap(leftCard, rightCard);
  };
}
var SORT_ORDERS = {
  leverage: rankGap,
  family: byField('family'),
  confidence: byField('conf', CONFIDENCE_PLACE),
  file: byField('file'),
  kind: byField('kind')
};
function markProgress(rootEl) {
  var doneCount = 0;
  var countEl = rootEl.querySelector('.ruled-count');
  findAll(rootEl, QUEUE_SEL + ' ' + CARD_SEL).forEach(function (cardEl) {
    var pickedRadio = cardEl.querySelector(RADIO_SEL + ':checked');
    var isDone = !!pickedRadio && pickedRadio.value !== 'defer';
    cardEl.classList.toggle(DONE_CLASS, isDone);
    if (isDone) doneCount += 1;
  });
  if (countEl) countEl.textContent = doneCount;
}
function sortQueue(rootEl, chosenButton, buttonList) {
  var queueEl = rootEl.querySelector(QUEUE_SEL);
  var cardList = findAll(queueEl, CARD_SEL);
  var orderName = chosenButton.dataset.sort;
  if (SORT_ORDERS.hasOwnProperty(orderName)) cardList.sort(SORT_ORDERS[orderName]);
  cardList.forEach(function (item) {
    queueEl.appendChild(item);
  });
  buttonList.forEach(function (button) {
    var isChosen = button === chosenButton;
    button.classList.toggle('on', isChosen);
    button.setAttribute('aria-pressed', isChosen ? 'true' : 'false');
  });
}
function copyText(promptText, afterCopy) {
  var board = navigator.clipboard;
  function copyBySelection() {
    var doc = document;
    var page = doc.body;
    var scratch = makeEl('textarea');
    scratch.value = promptText;
    page.appendChild(scratch);
    scratch.select();
    doc.execCommand('copy');
    page.removeChild(scratch);
    afterCopy();
  }
  if (board && board.writeText) board.writeText(promptText).then(afterCopy, copyBySelection);
  else copyBySelection();
}
function showCopied(button) {
  var label = button.textContent;
  button.textContent = COPIED_TEXT;
  setTimeout(function () {
    button.textContent = label;
  }, 2200);
}
// data-def is used as read; a bad selector throws uncaught.
function lightDefinition(rootEl, termEl) {
  var defSelector = termEl.getAttribute('data-def');
  var defEl = rootEl.querySelector(defSelector);
  var explainerEl;
  if (!defEl) return;
  explainerEl = rootEl.querySelector('.explainer');
  if (explainerEl) explainerEl.open = true;
  scrollToMiddle(defEl);
  defEl.classList.add(LIT_CLASS);
  setTimeout(function () {
    defEl.classList.remove(LIT_CLASS);
  }, 1600);
}
function initRatify(rootEl) {
  var buttonList = findAll(rootEl, '.sortctl button');
  findAll(rootEl, QUEUE_SEL + ' ' + RADIO_SEL).forEach(function (radioEl) {
    listen(radioEl, 'change', function () { markProgress(rootEl); });
  });
  markProgress(rootEl);
  listen(rootEl.querySelector('.next-unruled'), CLICK, function () {
    var openCard = rootEl.querySelector(QUEUE_SEL + ' ' + CARD_SEL + ':not(.' + DONE_CLASS + ')');
    if (openCard) scrollToMiddle(openCard);
  });
  buttonList.forEach(function (button) {
    listen(button, CLICK, function () { sortQueue(rootEl, button, buttonList); });
  });
  findAll(rootEl, '.discuss').forEach(function (discussButton) {
    listen(discussButton, CLICK, function () {
      copyText(discussButton.getAttribute('data-discuss'), function () {
        showCopied(discussButton);
      });
    });
  });
  findAll(rootEl, '.term').forEach(function (termEl) {
    listen(termEl, 'keydown', function (event) {
      var keyName = event.key;
      if (keyName === 'Enter' || keyName === ' ') {
        event.preventDefault();
        lightDefinition(rootEl, termEl);
      }
    });
    listen(termEl, CLICK, function () { lightDefinition(rootEl, termEl); });
  });
  listen(rootEl.querySelector('.dl'), CLICK, function () {
    var runText = rootEl.getAttribute(RUN_ATTR) || '';
    var fileName = FILE_STEM + (runText ? '-' + runText : '') + '.json';
    saveJson(ambitRulingsPayload(rootEl), fileName);
  });
}
function ambitAcceptAll(runName) {
  var foundRoot = document.querySelector('[' + RUN_ATTR + '="' + runName + '"]');
  var stem = runName ? FILE_STEM + '-' + runName : FILE_STEM;
  if (foundRoot) saveJson(ambitAcceptAllPayload(foundRoot), stem + '-accept-all.json');
}
window.initRatify = initRatify;
window.ambitAcceptAll = ambitAcceptAll;
findAll(document, '[' + RUN_ATTR + ']').forEach(function (rootEl) {
  initRatify(rootEl);
});
})();
// The data island's open lists, or null.
function ambitRatifyOpen(rootEl) {
  var islandSel = 'script.cp-ratify-open';
  var holder = rootEl.querySelector(islandSel);
  var parsed;
  if (!holder) {
    return null;
  }
  try {
    parsed = JSON.parse(holder.textContent);
    return { bulk: parsed.bulk || [], queue: parsed.queue || [] };
  } catch (error) {
    return null;
  }
}
function ambitDecidedBy(rootEl) {
  var box = rootEl.querySelector('[data-decided-by]');
  return box ? (box.value || '').trim() : '';
}
function ambitUnitRulings(rootEl) {
  var radioList = rootEl.querySelectorAll('input[type=radio]');
  var overrides = {};
  Array.prototype.forEach.call(radioList, function (radio) {
    var lane = radio.getAttribute('data-scope');
    if (!radio.checked || lane !== 'units' || radio.value === 'defer') {
      return;
    }
    overrides[radio.getAttribute('data-id')] = radio.value;
  });
  return overrides;
}
function ambitRulingsPayload(rootEl) {
  var radioList = rootEl.querySelectorAll('input[type=radio]');
  var result = { bulk: {}, queue: {} };
  var overrides, ruler;
  Array.prototype.forEach.call(radioList, function (radio) {
    var lane = radio.getAttribute('data-scope');
    if (!radio.checked || lane === 'units') {
      return;
    }
    result[lane][radio.getAttribute('data-id')] = radio.value;
  });
  overrides = ambitUnitRulings(rootEl);
  if (Object.keys(overrides).length) {
    result.units = overrides;
  }
  ruler = ambitDecidedBy(rootEl);
  if (ruler) {
    result.decided_by = ruler;
  }
  return result;
}
// Rules every open item, keeping explicit choices.
function ambitAcceptAllPayload(rootEl) {
  var radioList = rootEl.querySelectorAll('input[type=radio]');
  var chosen = {};
  var lanes = ['bulk', 'queue'];
  var result = { bulk: {}, queue: {} };
  var fillCount = 0;
  var openIds, overrides, ruler, runText, bulkCount, queueCount;
  Array.prototype.forEach.call(radioList, function (radio) {
    var lane = radio.getAttribute('data-scope');
    var key = lane + ':' + radio.getAttribute('data-id');
    if (lane === 'units') {
      return;
    }
    if (!(key in chosen)) {
      chosen[key] = null;
    }
    if (radio.checked) {
      chosen[key] = radio.value;
    }
  });
  openIds = ambitRatifyOpen(rootEl);
  if (openIds === null) {
    openIds = { bulk: [], queue: [] };
    Object.keys(chosen).forEach(function (key) {
      var cut = key.indexOf(':');
      var lane = key.slice(0, cut);
      if (lane === 'bulk' || lane === 'queue') {
        openIds[lane].push(key.slice(cut + 1));
      }
    });
  }
  lanes.forEach(function (lane) {
    openIds[lane].forEach(function (itemId) {
      var value = chosen[lane + ':' + itemId];
      if (!value || (lane === 'queue' && value === 'defer')) {
        value = lane === 'bulk' ? 'accept' : 'keep';
        fillCount += 1;
      }
      result[lane][itemId] = value;
    });
  });
  overrides = ambitUnitRulings(rootEl);
  if (Object.keys(overrides).length) {
    result.units = overrides;
  }
  ruler = ambitDecidedBy(rootEl);
  if (ruler) {
    result.decided_by = ruler;
  }
  runText = rootEl.getAttribute('data-ratify') || '';
  bulkCount = Object.keys(result.bulk).length;
  queueCount = Object.keys(result.queue).length;
  result.accept_all = {
    run: runText,
    filled: fillCount,
    accepted: { bulk_groups: bulkCount, queue_items: queueCount }
  };
  return result;
}
"""


_TERM_TITLES = {
    "def-unit": "one reusable piece of code — tap for the full definition",
    "def-family": "units sharing the same structural shape — tap for more",
    "def-owner": "owner defines a shape; filler pours content in — tap for more",
    "def-cluster": "near-identical copies of one unit — tap for more",
    "def-ruling": "your call: keep / wrong / defer — tap for more",
    "def-leverage": "the queue's default order — rulings that pay off most "
                    "come first; tap for the full definition",
}


def _safe_slug(slug: str) -> str:
    """The run slug is interpolated into HTML ids, data-attributes, and JS
    selectors across the screen; it derives from a run DIRECTORY NAME, which
    a hostile repo controls. Coerce it to an id-safe class ONCE at the entry
    so every downstream interpolation is safe by construction — a cleaner
    guarantee than esc() at each of dozens of sinks."""
    return re.sub(r"[^A-Za-z0-9_-]", "-", slug or "")


def _def_id(base: str, slug: str) -> str:
    """The id of one definition on one run's screen: the base, then the
    run's slug made id-safe here, so a caller passing a raw run name still
    gets an id that cannot leave its attribute."""
    return f"{base}--{_safe_slug(slug)}" if slug else base


def _term(word: str, def_base: str, slug: str) -> str:
    # a term is an in-page jump — keyboard-reachable (tabindex) and
    # announced as a link; the JS Enter/Space path mirrors the click.
    return (f'<span class="term" tabindex="0" role="link" '
            f'data-def="#{_def_id(def_base, slug)}" '
            f'title="{esc(_TERM_TITLES[def_base])}">{esc(word)}</span>')


def _radio(scope: str, item_id: str, options, slug: str) -> str:
    name = esc(f"{slug}:{scope}:{item_id}" if slug else f"{scope}:{item_id}")
    parts = []
    for value, label, checked in options:
        parts.append(
            f'<label class="r"><input type="radio" name="{name}" '
            f'data-scope="{esc(scope)}" data-id="{esc(item_id)}" '
            f'value="{esc(value)}"{" checked" if checked else ""}> '
            f'{esc(label)}</label>')
    return "".join(parts)


SAFETY_PLAN = (
    '<p class="safety-lead">If you later approve consolidating these copies, '
    'this is the exact sequence — nothing happens before your approval:</p>'
    '<ol class="safety">'
    '<li>tests are written to <b>pin</b> today\'s behavior — and must pass on '
    'your <b>current code</b> first</li>'
    '<li>the copies are consolidated into <b>one shared unit</b></li>'
    '<li>the <b>same tests</b> must pass on it — proof nothing broke</li>'
    '<li>it ships as a <b>reviewable change</b> that YOU approve — one revert '
    'undoes it</li>'
    '</ol>')


def _pick_examples(units: list, families: list, duplication: dict) -> dict:
    """Real examples from THIS scan for the explainer — generated, never
    canned, so the explainer teaches a newcomer with examples
    from their own scan."""
    ex = {}
    clusters = [c for c in (duplication or {}).get("clusters") or []
                if not is_same_site(c)]   # never teach with a phantom
    if clusters:
        # the definition says "copies living in different files" — so the
        # example must show two files, with clean function-like names, or a
        # cold reviewer meets a counterexample in the first minute
        def score(c):
            files = {m["file"] for m in c["members"]}
            hooks_clean = all(
                " " not in m["anchor"].split("::")[-1] for m in c["members"])
            return (len(files) > 1, hooks_clean, c.get("size", 0) == 2,
                    c.get("mean_similarity", 0))
        ex["cluster"] = max(clusters, key=score)
    fams = [f for f in families or []
            if f.get("name") not in ("singletons", "unassigned")
            and f.get("members")]
    if fams:
        ex["family"] = max(fams, key=lambda f: len(f["members"]))
    by_anchor = {u["anchor"]: u for u in units}
    if "cluster" in ex:
        medoid = ex["cluster"].get("medoid")
        m = next((m for m in ex["cluster"]["members"]
                  if m["anchor"] == medoid), ex["cluster"]["members"][0])
        ex["unit"] = by_anchor.get(m["anchor"],
                                   {"anchor": m["anchor"],
                                    "file": m["file"],
                                    "hook": m["anchor"].split("::")[-1],
                                    "hint": ""})
    elif units:
        ex["unit"] = sorted((u for u in units if u.get("hint")),
                            key=lambda u: u["anchor"])[0] \
            if any(u.get("hint") for u in units) \
            else sorted(units, key=lambda u: u["anchor"])[0]
    owners = sorted((u for u in units
                     if u.get("role") == "structure_owner"
                     and u.get("confidence") == "high"),
                    key=lambda u: u["anchor"])
    if owners:
        ex["owner"] = owners[0]
        fillers = sorted(
            (u for u in units if u.get("role") == "filler"
             and (u.get("parent") == owners[0]["anchor"]
                  or u.get("family_structural")
                  == owners[0].get("family_structural"))),
            key=lambda u: (u.get("parent") != owners[0]["anchor"],
                           u["anchor"]))
        if fillers:
            ex["filler"] = fillers[0]
    return ex


def _explainer(units: list, families: list, duplication: dict,
               slug: str) -> str:
    ex = _pick_examples(units, families, duplication)
    d = lambda base: _def_id(base, slug)          # noqa: E731
    w = []
    w.append('<details class="explainer" open>')
    w.append("<summary>What you are looking at — start here (2 minutes)"
             "</summary>")
    w.append("<p>A read-only scan mapped the reusable building blocks of this "
             "repository. The words below are the only vocabulary this screen "
             "uses; every dotted-underlined word anywhere on it taps back to "
             "these definitions.</p>")
    w.append("<dl>")

    u = ex.get("unit")
    unit_ex = ""
    if u:
        unit_ex = (f' <i class="ex">Example from your scan: '
                   f'<code>{esc(u.get("hook", u["anchor"].split("::")[-1]))}'
                   f'</code> in <code>{esc(u.get("file", ""))}</code>'
                   f'{" — " + esc(u["hint"]) if u.get("hint") else ""}.</i>')
    w.append(f'<div class="hl-target" id="{d("def-unit")}"><dt>Unit</dt>'
             f'<dd>One reusable piece of code: a function, a template, a '
             f'query helper.{unit_ex}</dd></div>')

    f = ex.get("family")
    fam_ex = ""
    if f:
        n_members = len(f["members"])
        fam_ex = (f' <i class="ex">Example from your scan: '
                  f'<code>{esc(f["name"])}</code> '
                  f'({n_members} {count_word(n_members, "unit", "units")}).</i>')
    w.append(f'<div class="hl-target" id="{d("def-family")}"><dt>Family</dt>'
             f'<dd>Units that share the same structural shape, grouped.'
             f'{fam_ex}</dd></div>')

    o, fl = ex.get("owner"), ex.get("filler")
    own_ex = ""
    if o:
        # hoisted out of the f-string: a {…} expression spanning lines is
        # PEP 701 (3.12+) and fails at IMPORT on 3.11, the oldest Python
        # this package supports
        fills = (' that <code>' + esc(fl["anchor"]) + '</code> fills'
                 if fl else "")
        own_ex = (f' <i class="ex">Example from your scan: '
                  f'<code>{esc(o["anchor"])}</code> owns a shape'
                  f'{fills}.</i>')
    w.append(f'<div class="hl-target" id="{d("def-owner")}"><dt>Structure '
             f'owner vs filler</dt><dd>An owner DEFINES a shape others reuse; '
             f'a filler pours content into an existing shape. Why you care: '
             f'owners are the units worth investing in; fillers should stay '
             f'thin.{own_ex}</dd></div>')
    # "leverage" is the queue's DEFAULT sort key, so it gets a definition
    # like every other word on this screen
    w.append(f'<div class="hl-target" id="{d("def-leverage")}">'
             f'<dt>Leverage</dt>'
             '<dd>The queue&#39;s default order: rulings that pay off most '
             'come first — the biggest duplicate clusters (one ruling '
             'settles many copies), then shape-defining owners, then the '
             'biggest families.</dd></div>')
    # the pill on every "delegates to" line jumps here — the keyboard/touch
    # path the tag's hover tip alone could not give
    w.append(f'<div class="hl-target" id="{d("def-judged")}">'
             f'<dt>JUDGED</dt>'
             '<dd>An assistant read the code and recorded its judgement '
             'about shape — nobody measured it; this scan has no '
             'instrument for includes, calls, or uses. Every '
             '&quot;delegates to&quot; line wears this word.</dd></div>')

    c = ex.get("cluster")
    clu_ex = ""
    if c:
        sides = [f'<code>{esc(m["anchor"].split("::")[-1])}</code> at '
                 f'<code>{esc(m["file"])}:{esc(m["line"])}</code>'
                 for m in c["members"][:2]]
        hooks = {m["anchor"].split("::")[-1] for m in c["members"]}
        tail = " — same body, different name" if len(hooks) > 1 \
            else " — same body in both places"
        clu_ex = (f' <i class="ex">Example from your scan: '
                  f'{" and ".join(sides)}{tail}.</i>')
    w.append(f'<div class="hl-target" id="{d("def-cluster")}"><dt>Duplicate '
             f'cluster</dt><dd>Near-identical copies of the same unit living '
             f'in different files.{clu_ex}</dd></div>')

    w.append(f'<div class="hl-target" id="{d("def-why-merge")}"><dt>Why '
             'merging duplicates matters</dt><dd>One shared unit means you '
             'fix a bug once, not once per copy · behavior stays consistent '
             'everywhere · a smaller codebase is a smaller context for people '
             'and LLMs · every future change costs 1× instead of N×. '
             'Spread-out copies silently drift apart — that drift is where '
             'bugs live. Merging means the copies are consolidated, with '
             'proof (the safety steps shown on each cluster) — never code '
             'casually thrown away.</dd></div>')

    w.append(f'<div class="hl-target" id="{d("def-ruling")}"><dt>What ruling '
             'does</dt><dd>Your ruling turns the machine\'s DRAFT into the '
             'company\'s OFFICIAL map. <b>keep</b> = the machine is right · '
             '<b>wrong</b> = it isn\'t (say why if you can) · <b>defer</b> = '
             'decide later. Nothing changes anywhere until the rulings file '
             'is exported and ingested — and no code changes even then.'
             '</dd></div>')

    w.append("</dl></details>")
    return "".join(w)


def _discuss_prompt(q: dict, sug, cluster) -> str:
    """The self-contained prompt the Discuss button copies: everything an
    outside LLM needs, no context assumed, pasteable anywhere. Zero backend —
    the page never phones home."""
    lines = [
        "You are helping a code reviewer ratify one item of a draft map of "
        "their codebase's reusable units.",
        f'ITEM: {q["anchor"]} (unit "{q.get("hook", "")}" in file '
        f'{q.get("file", "")})',
        f'Machine-proposed classification: structural family '
        f'"{q.get("family_structural") or "none"}", role '
        f'"{q.get("role", "")}"'
        + (f', declared family "{q["family_declared"]}"'
           if q.get("family_declared") else ""),
        f'Flagged for human review because: {q.get("why", "")}',
    ]
    if q.get("hint"):
        lines.append(f'Name hint: {q["hint"]}')
    if q.get("evidence"):
        lines.append(f'Structural evidence: {q["evidence"]}')
    if cluster:
        peers = ", ".join(
            f'{m["file"]}:{m["line"]}' for m in cluster["members"]
            if m["anchor"] != q["anchor"])
        copies = count_word(cluster["size"], "near-identical copy",
                            "near-identical copies")
        lines.append(f'Duplicate cluster {cluster["id"]}: '
                     f'{cluster["size"]} {copies}; the other '
                     f'copies live at {peers}.')
    if sug:
        lines.append(f'Ambit\'s suggestion: {sug["ruling"]} — '
                     f'{sug["rationale"]}')
    lines.append(
        "Definitions: a unit is one reusable piece of code; a family groups "
        "units sharing the same structural shape; a structure owner defines "
        "a shape others reuse, a filler pours content into it; a duplicate "
        "cluster is near-identical copies of one unit in different files. "
        "Ruling 'keep' means the proposed classification is right; 'wrong' "
        "means it isn't.")
    lines.append(
        "Task: argue both sides (keep vs wrong) from the evidence above, "
        "then recommend one ruling in plain words.")
    return "\n".join(lines)


def _cause_clause(succ: dict | None) -> str:
    """The engine verdict, in shell.py's own words. Imported lazily at call
    time: report.py is imported BY shell.py (RATIFY_CSS/RATIFY_JS), so a
    module-level import here would close the cycle.

    ONLY the two decisive verdicts print here. "unknown" and
    "baseline-unstamped" both mean "cannot tell", which is the Audits
    row's story to tell — this card's job is the ruling warning, and a
    clause that adds no information earns no characters on a second
    surface. It is not a second spelling of the same fact, it is silence
    where there is no fact; the row still says it in full.

    This is why the rule exists: a run whose verdicts are all unknown would
    otherwise repeat on every surfaced row a sentence already on the other
    screen, and count that weight against the page-weight ceiling."""
    from .shell import _CAUSE
    cause = (succ or {}).get("cause")
    return _CAUSE[cause] if cause in ("same", "differs") else ""


def _succession_note(succ: dict | None) -> str:
    """The Ratify half of the succession warning. A unit whose cluster
    SUCCEEDS a cluster the human already ruled is exactly where they think
    "I already ruled this" — so the card says the opposite, plainly, before
    they act.

    `succ` = {"was": <old id>, "ruled_in": <run name> | "", "cause": <the
    engine verdict>} and is absent entirely when the cluster carries
    no `succeeds` — then this prints NOTHING (no ghost chip, no
    "succeeds: none").

    HARD constraint: nothing here may imply that the ruling, the merge
    record or the ratification carried. They did not — the old ruling was
    made on anchors this code no longer has."""
    if not succ or not succ.get("was"):
        return ""
    old = esc(str(succ["was"]))
    where = str(succ.get("ruled_in") or "")
    # neither branch asserts that the CODE moved. An engine change
    # alone renumbers clusters too (a byte-identical checkout renumbers
    # when only the engine is upgraded), so the cause is
    # exactly what this artifact cannot name. Say the provenance, name both
    # possible causes, claim neither. The same stance as shell.py's row note.
    #
    # Where the artifacts carry an engine identity this card names the
    # verdict too -- the SAME string shell.py's row uses (shell._CAUSE,
    # keyed by shell.engine_verdict), so one snapshot can never get two
    # spellings across two surfaces.
    cause = _cause_clause(succ)
    if where:
        # the recognition case: we can SEE the old ruling in this cockpit
        return (f'<div class="succ-note">You may have ruled this finding '
                f'before under another number: it covers the same files '
                f'<b>{old}</b> did, and this cluster succeeds it. '
                f'<b>{old} was ruled in {esc(where)}, and that ruling did '
                f'not carry here</b> — a ruling made on the old anchors '
                f'cannot cover these ones, so this unit is asking again.'
                f'{" " + cause if cause else ""}</div>')
    # the predecessor's ruling state is UNKNOWN (its run is not on this
    # page, or it was never ruled): say the provenance, claim nothing else
    return (f'<div class="succ-note">Renumbered, not re-found — this '
            f'cluster covers the same files <b>{old}</b> did, and succeeds '
            f'it.{" " + cause if cause else ""} Nothing carries across a '
            f'renumbering: no ruling, '
            f'merge record or ratification on {old} covers this code.'
            f'</div>')


def _nocarry_clause(renumbered, successor: str) -> str:
    """The named exceptions to a superseded run's carry claim: the findings
    THIS run ruled whose cluster the successor renumbered. `renumbered` is
    a list of (old id, new id) pairs; empty prints NOTHING — an absence is
    never rendered as a fact, and a run with no exception must not be told
    it has one."""
    exc = list(renumbered or [])
    if not exc:
        return ""
    named = ", ".join(f"{esc(str(o))} (now {esc(str(n))})"
                      for o, n in exc[:6])
    more = f" and {len(exc) - 6} more" if len(exc) > 6 else ""
    n = len(exc)
    return (f'<span class="nocarry"> <b>{n} '
            f'{count_word(n, "finding", "findings")} you ruled here '
            f'{count_word(n, "was", "were")} renumbered there because that '
            f'code moved, and {count_word(n, "that ruling", "those rulings")} '
            f'did not carry</b>: {named}{more}. '
            f'{count_word(n, "It asks", "They ask")} you again on '
            f'{esc(successor)}&#39;s own queue.</span>')


def _qcard(rank: int, q: dict, sug, cluster, slug: str,
           succ: dict | None = None, known: set | None = None) -> str:
    w = []
    csize = cluster["size"] if cluster else 0
    w.append(
        f'<article class="qcard" data-anchor="{esc(q["anchor"])}" '
        f'data-rank="{rank}" data-cluster-size="{esc(csize)}" '
        f'data-family="{esc(q.get("family_structural") or "")}" '
        f'data-conf="{esc(q.get("confidence") or "")}" '
        f'data-file="{esc(q.get("file", ""))}" '
        f'data-kind="{esc(q.get("granularity", ""))}">')
    proposed = (f'{q.get("family_structural") or "—"} · '
                f'{q.get("role", "")}')
    if q.get("family_declared"):
        proposed += f' → {q["family_declared"]}'
    w.append(f'<div class="hd"><code>{esc(q["anchor"])}</code>'
             f'<span class="prop">proposed: {esc(proposed)}</span>'
             f'<span class="why">flagged: {esc(q["why"])}</span></div>')
    if sug:
        w.append(f'<div class="suggest">Ambit suggests: '
                 f'<b>{esc(sug["ruling"])}</b> — {esc(sug["rationale"])}'
                 f'</div>')
    else:
        w.append('<div class="suggest none">no suggestion — the machine '
                 'passed on this one; the evidence below is all there is.'
                 '</div>')
    evid = esc(q.get("hint", ""))
    if q.get("evidence"):
        evid += (" — " if evid else "") + esc(q["evidence"])
    if cluster:
        peers = ", ".join(
            f'<code>{esc(m["file"])}:{esc(m["line"])}</code>'
            for m in cluster["members"] if m["anchor"] != q["anchor"])
        evid += (f'{" · " if evid else ""}in duplicate cluster '
                 f'<b>{esc(cluster["id"])}</b> ({esc(cluster["size"])} '
                 f'{count_word(cluster["size"], "copy", "copies")}; '
                 f'the others: {peers})')
    if evid:
        w.append(f'<div class="evid">{evid}</div>')
    # a flagged unit that delegates says so WITH the evidence, above the
    # ruling controls — the shape context belongs before the ruling, not
    # after it. An absent parent prints nothing (the succession rule:
    # no empty chip, no line held open).
    if q.get("parent"):
        w.append(delegates_line(q["parent"], known, def_slug=slug))
    # above the controls, never below them: the reason this unit is asking
    # again must arrive BEFORE the ruling is made, not after it — the
    # placement keeps it in front of a control the one-click path never
    # scrolls past
    w.append(_succession_note(succ))
    w.append('<div class="rule">'
             + _radio("queue", q["anchor"],
                      [("keep", "keep", False), ("wrong", "wrong", False),
                       ("defer", "defer", True)], slug)
             + f'<button class="discuss" data-discuss='
               f'"{esc(_discuss_prompt(q, sug, cluster))}">'
               f'Discuss — copy a prompt for any LLM</button></div>')
    if cluster:
        # folded, everywhere it renders: verbatim repetition on
        # hundreds of cards reads as template noise
        w.append('<details class="safety-fold"><summary>if you later '
                 'approve consolidating — the 4-step safety plan'
                 '</summary>' + SAFETY_PLAN + '</details>')
    w.append("</article>")
    return "".join(w)


def _open_channel_island(slug: str, bulk: list, queue: list,
                         ruled: set) -> str:
    """The run's complete OPEN ruling channel as JSON, in render order.

    `bulk` is the unfiltered group list (ids are `g<i>` over THAT list —
    they are never renumbered, so a fully-ruled group is skipped, not
    dropped); `queue` is already filtered to the open units. Every `<`
    becomes its JSON escape, so a hostile anchor can never close the
    script element (the same escaping rule the other embedded-JSON islands
    use)."""
    open_bulk = [f"g{i}" for i, g in enumerate(bulk)
                 if not all(m["anchor"] in ruled for m in g["members"])]
    data = {"run": slug, "bulk": open_bulk,
            "queue": [q["anchor"] for q in queue]}
    payload = script_json(data)
    return (f'<script type="application/json" class="cp-ratify-open">'
            f'{payload}</script>')


def ratify_screen(draft: dict, duplication: dict,
                  suggestions: dict | None = None, slug: str = "",
                  ruled: set | None = None, depth: str = "auto",
                  successor: str = "", ruled_by: dict | None = None,
                  succession: dict | None = None,
                  renumbered: list | None = None) -> str:
    """The full ratification content for ONE run, embeddable in the shell.
    `slug` scopes every id and radio-group name so many runs coexist on one
    surface; empty slug keeps the unscoped ids.

    `ruled` = anchors that already carry a human ruling (carried over or
    from a prior session): those units are HIDDEN — nothing to ask — but
    bulk group ids are NEVER renumbered (the ingest recomputes g<i> from
    the same draft, so hiding must not reindex).

    `depth` is the page-weight budget:
      "full"    — every row, no caps (ambit cockpit --depth full);
      "auto"    — the caps below, each declaring exactly what it cut;
      "summary" — this run was SUPERSEDED by `successor`, a newer scan of
                  the same repository that carried its rulings forward for
                  every unit whose code did not move, so its rows are not
                  drawn at all.
    In every mode the OPEN-CHANNEL island is complete, so the accept-all
    artifact rules every open item no matter how little was rendered.

    `succession` maps cluster id → the id it succeeds plus where that
    predecessor was ruled, so a unit whose finding was RENUMBERED by a
    refactor between scans can say so before it is ruled again.
    Empty/absent for every cluster the scan left unclaimed.

    `renumbered` is the same story seen from the OTHER side, and it exists
    so the two never contradict each other on one screen: the
    (old id, new id) pairs this run RULED that `successor` renumbered —
    i.e. exactly the rulings the carry claim above does not cover."""
    ruled = ruled or set()
    ruled_by = ruled_by or {}
    succession = succession or {}
    slug = _safe_slug(slug)                 # id-safe by construction
    units = draft.get("units", [])
    stats = draft.get("stats", {})
    families = draft.get("families", [])
    bulk, queue = queue_units(units)
    dup = duplication or {"clusters": [], "unanchored": [], "too_short": [],
                          "stats": {}}
    queue, cluster_of = leverage_sort(queue, units, dup)
    queue = [q for q in queue if q["anchor"] not in ruled]
    sugg = (suggestions or {}).get("suggestions") or {}
    out = []
    w = out.append

    # the OPEN CHANNEL island — every open bulk group id and every open
    # queue anchor, in the exact order this screen renders them.
    # `ambitAcceptAllPayload` composes the rulings file from THIS, and reads
    # the DOM only for the human's explicit picks, so the artifact never
    # depends on how much of the queue the page drew. Without it, any render
    # cap silently shrinks the accept-all file — a dishonest number, one
    # layer down.
    w(_open_channel_island(slug, bulk, queue, ruled))

    w(f'<p class="sub appendix">repository: <span class="mono">'
      f'{esc(str(draft.get("repo", "")))}</span> · engine '
      f'{esc(str(draft.get("engine", "")))}</p>')

    if depth == "summary":
        # a SUPERSEDED run — a newer scan of the same repository already
        # carried these rulings forward — draws no rows at all. The island
        # above still carries its complete open channel,
        # so the accept-all button beside this note rules every one of the
        # items named here. Nothing is lost; it is not DRAWN.
        n_q = len(queue)
        n_g = sum(1 for g in bulk
                  if not all(m["anchor"] in ruled for m in g["members"]))
        # a count of nothing is not said — "and 0 bulk groups" reads as a
        # finding about zero
        # each noun keeps its own verb — "open" already means "flagged
        # units" on the Ratify tile, and one word must not mean two things
        # 30 cm apart
        parts = []
        if n_q:
            parts.append(count_phrase([(n_q, "flagged unit")])
                         + f' still {count_word(n_q, "needs", "need")} your '
                           f'ruling')
        if n_g:
            parts.append(count_phrase([(n_g, "bulk group")])
                         + f' {count_word(n_g, "is", "are")} still to accept')
        if parts:
            still = (" and ".join(parts) + " — the accept-all file above "
                     "rules every one of them.")
        else:
            still = ("nothing on it is waiting for you — every unit "
                     "already carries your ruling.")
        # Rulings carry by ANCHOR: forward for every unit whose code did not
        # move, and for no other. Succession is set on ZERO anchor overlap,
        # which is exactly what an anchor-keyed carry cannot cross, so for the
        # units a succession pairs — and for them alone — the carry provably
        # did not happen. The note below therefore claims the carry the
        # anchors support and names the exceptions it can see, rather than
        # implying either that everything carried or that nothing did.
        w(f'<div class="artnote">This scan is <b>superseded by '
          f'{esc(successor)}</b> — a newer scan of the same repository, '
          f'which carried your rulings forward for every unit whose code '
          f'did not move.{_nocarry_clause(renumbered, successor)} Its '
          f'queue is not shown on this screen: {still} To draw this run in '
          f'full, rebuild with <code>ambit cockpit --depth full</code>.'
          f'</div>')
        return chr(10).join(out)

    # the "who decided, and how" field. Optional, verbatim, absent when
    # blank — nobody is named as ruling what they did not rule. It rides
    # into BOTH composers, so it sits where BOTH are reached: the accept-all
    # button is at the top of this panel and the plain download at the
    # bottom, and a field beside only one of them is a field the other path
    # never meets.
    w(f'<div class="decidedby"><label for="decided-by-{slug}">Who is '
      f'ruling? <span class="sub">(optional — written into the rulings '
      f'file exactly as you type it, e.g. “Platform team (delegated)”)</span></label>'
      f'<input id="decided-by-{slug}" type="text" '
      f'data-decided-by="{esc(slug)}" maxlength="300" '
      f'placeholder="your name (direct) or who delegated it"></div>')

    w(_explainer(units, families, dup, slug))

    from .duplication import real_cluster_rate
    _honest = real_cluster_rate(dup)
    dup_rate = (_honest if _honest is not None
                else stats.get("duplication_rate", 0.0))
    w('<div class="chips">')
    # labels are literal chrome (never scanned data), so they may carry
    # markup: the dup-rate is a FORMULA (distinct duplicate sites over
    # fingerprinted units) and states its method like every other derived
    # number (the .method style rides the shell this screen lives in)
    # each chip is (value, label when exactly one, label otherwise); the
    # dup-rate is a percentage, so its two labels are the same text
    pct_label = ('units in duplicate clusters '
                 '<span class="method modeled" title="computed from a formula, '
                 'not measured — distinct duplicate sites ÷ fingerprinted '
                 'units">MODELED</span>')
    for value, one, many in [
            (stats.get("units", len(units)), "unit", "units"),
            (stats.get("families", ""),
             '<span title="units sharing the same structural shape, '
             'grouped by the scan">structural family</span>',
             '<span title="units sharing the same structural shape, '
             'grouped by the scan">structural families</span>'),
            (stats.get("roles", {}).get("structure_owner", 0),
             "structure owner", "structure owners"),
            (stats.get("roles", {}).get("filler", 0), "filler", "fillers"),
            # the remainder named: owners + fillers do not sum to units,
            # so without this chip every run would show an unlabeled gap
            (max(0, stats.get("units", len(units))
                 - stats.get("roles", {}).get("structure_owner", 0)
                 - stats.get("roles", {}).get("filler", 0)),
             "other role", "other roles"),
            (f"{round(dup_rate * 100, 1)}%", pct_label, pct_label),
            (sum(1 for c in dup.get("clusters", [])
                 if not is_same_site(c)),
             "duplicate cluster", "duplicate clusters")]:
        w(f'<div class="chip"><b>{esc(str(value))}</b>'
          f'<span>{count_word(value, one, many)}</span></div>')
    w("</div>")

    # the cap is computed BEFORE the progress bar so the bar counts what
    # is actually rulable on screen — "0 ruled of 163" over 40 drawn cards
    # is a number a human can never reach
    cap_q = len(queue) if depth == "full" else _QUEUE_CAP
    drawn_queue = queue[:cap_q]
    # a sticky "0 ruled of 40" over a 163-unit queue lets a reviewer finish
    # at "40 ruled of 40" believing they are done — they finished 24%. The
    # bar names both denominators.
    drawn_note = ("" if len(drawn_queue) == len(queue) else
                  f' drawn · {len(queue)} need your ruling')

    w(f'<div class="queuebar"><b>{len(queue)} of {len(units)}</b> '
      f'{_term(count_word(len(units), "unit", "units"), "def-unit", slug)} '
      f'{count_word(len(queue), "needs", "need")} a human ruling '
      f'({round(100 * len(queue) / max(1, len(units)), 1)}%); everything '
      f'else is bulk-acceptable below. '
      f'{_term("Your ruling", "def-ruling", slug)} is the authority here '
      f'— the machine only advises.</div>')

    w(f'<div class="progressbar" id="progressbar'
      f'{"-" + slug if slug else ""}"><span><b class="ruled-count" '
      f'id="ruled-count{"-" + slug if slug else ""}">0</b> ruled '
      f'of {len(drawn_queue)}{drawn_note}</span>'
      f'<button class="next-unruled" id="next-unruled'
      f'{"-" + slug if slug else ""}">next unruled</button>'
      f'<span class="sortctl" id="sortctl{"-" + slug if slug else ""}">'
      f'sort by '
      f'<button data-sort="leverage" class="on" aria-pressed="true">'
      f'leverage</button>'
      f'<button data-sort="family" aria-pressed="false">family</button>'
      f'<button data-sort="confidence" aria-pressed="false">confidence'
      f'</button>'
      f'<button data-sort="file" aria-pressed="false">file</button>'
      f'<button data-sort="kind" aria-pressed="false">kind</button>'
      f'</span></div>')

    w(f'<h2>Bulk accepts — high-confidence groups, by '
      f'{_term("family", "def-family", slug)}</h2>')
    # fully-ruled groups are skipped, but the ENUMERATION index keeps
    # counting so g<i> ids never renumber (the ingest recomputes them from
    # the same draft) — the cap slices the skipped list, never the index
    open_groups = [(i, g) for i, g in enumerate(bulk)
                   if not all(m["anchor"] in ruled for m in g["members"])]
    cap_g = len(open_groups) if depth == "full" else _BULK_GROUPS_CAP
    drawn_groups = open_groups[:cap_g]
    shown_groups = len(drawn_groups)
    if len(open_groups) > shown_groups:
        # the cut is stated in UNITS, the honest measure of what a GROUP
        # cap actually costs a reader
        kept_u = sum(g["count"] for _, g in drawn_groups)
        all_u = sum(g["count"] for _, g in open_groups)
        # the denominator is the units in OPEN groups — not the run's
        # whole bulk population, which also holds groups a carried ruling
        # already closed
        w(f'<div class="artnote">showing the {shown_groups} largest of '
          f'{len(open_groups)} bulk groups still to accept — they hold '
          f'{kept_u} of the {all_u} units in those groups. The accept-all '
          f'file above still accepts all {len(open_groups)}; to draw every '
          f'group, rebuild with <code>ambit cockpit --depth full</code>.'
          f'</div>')
    for i, g in drawn_groups:
        fam, role, declared = g["key"]
        head = f"{fam or '—'} · {role or '—'}"
        if declared:
            head += f" → declared “{declared}”"
        w('<div class="card"><div class="hd">')
        w(f"<b>{esc(head)}</b>"
          f'<span class="count">{esc(g["count"])} '
          f'{count_word(g["count"], "unit", "units")}</span>')
        w(_radio("bulk", f"g{i}", [("accept", "accept all", True),
                                   ("reject", "reject group", False)], slug))
        w("</div><details><summary>members</summary><ul class=\"members\">")
        mcap = len(g["members"]) if depth == "full" else _MEMBERS_CAP
        for m in g["members"][:mcap]:
            w(f'<li><code>{esc(m["anchor"])}</code>'
              f'{" — " + esc(m["hint"]) if m.get("hint") else ""}</li>')
        if len(g["members"]) > mcap:
            # the SAME wording the families browser uses — one name per
            # concept, applied to omissions too
            w(f'<li class="empty">… and {len(g["members"]) - mcap} more'
              f'</li>')
        w("</ul></details></div>")
    if not bulk:
        w('<p class="appendix">none</p>')
    elif shown_groups == 0:
        # with every group carried-ruled and hidden, the heading would sit
        # directly above the flagged QUEUE cards — reading as if they were
        # the high-confidence groups — so the empty state says so.
        w('<p class="appendix">all bulk groups here are already ruled — '
          'carried from the baseline; only the fresh or changed units '
          'below still need you</p>')

    # (A heading must not DUPLICATE the panel title. This one is a
    # sub-section label — Bulk accepts and the drift report each carry one,
    # and without its own the queue would read as part of "Bulk accepts".)
    if queue:
        w('<h2>Flagged low-confidence units — one by one</h2>')
        if len(queue) > len(drawn_queue):
            lev = _term("leverage", "def-leverage", slug)
            w(f'<div class="artnote">showing the {len(drawn_queue)} '
              f'highest-leverage of {len(queue)} flagged units — {lev} '
              f'order puts the rulings that pay off most first, and the '
              f'sort buttons above re-order these {len(drawn_queue)}, not '
              f'all {len(queue)}. The accept-all file above still rules '
              f'all {len(queue)} of them; to draw every card, rebuild with '
              f'<code>ambit cockpit --depth full</code>.</div>')
        w(f'<section class="queue" id="queue'
          f'{"-" + slug if slug else ""}">')
        known = {x["anchor"] for x in units}
        for rank, q in enumerate(drawn_queue):
            qc = cluster_of.get(q["anchor"])
            w(_qcard(rank, q, sugg.get(q["anchor"]), qc, slug,
                     succession.get(str(qc["id"])) if qc else None,
                     known=known))
        w("</section>")
    else:
        w('<p class="appendix">empty — nothing ambiguous</p>')

    w(f'<h2><span class="term" tabindex="0" role="link" '
      f'data-def="#{_def_id("def-cluster", slug)}" '
      f'title="{esc(_TERM_TITLES["def-cluster"])}">Duplication clusters</span>'
      f' — the drift report</h2>')
    # the control is an OVERRIDE, and an override that is not explained is
    # a trap — say what it beats before it is used
    w('<p class="sub appendix">Each copy below can be ruled on its own: a '
      'keep or wrong here overrides whatever its bulk group or queue entry '
      'says, and is written into the rulings file as its own decision. '
      '“leave to its group” is the resting state — it changes nothing.</p>')
    dstats = dup.get("stats", {})
    if dstats:
        # derived from the cluster list with the same is_same_site
        # predicate every other surface applies, never from the raw stats
        # blob, so this line and the chip above cannot contradict each
        # other on one screen.
        real_clusters = [c for c in dup.get("clusters", [])
                         if not is_same_site(c)]
        site_set = {(m["file"], str(m.get("line"))) for c in real_clusters
                    for m in distinct_sites(c)}
        n_sites = len(site_set)
        n_snippets = dstats.get("units_with_snippets", 0)
        n_real = len(real_clusters)
        w(f'<p class="sub appendix">{n_sites} '
          f'{count_word(n_sites, "duplicated code site", "duplicated code sites")} '
          f'among {esc(n_snippets)} '
          f'{count_word(n_snippets, "fingerprinted unit", "fingerprinted units")} '
          f'{count_word(n_sites, "sits", "sit")} in {n_real} '
          f'{count_word(n_real, "near-duplicate cluster", "near-duplicate clusters")} '
          f'(same-site descriptions excluded). LEGACY or duplicated is a '
          f'state, not a verdict — each cluster below shows the safe way '
          f'out.</p>')
    # POST-cluster phantoms (every member at one file:line) — a different
    # concept from duplication.py's PRE-fingerprint `same_site` unit bucket
    # rendered in the appendix below; the two must never share a label
    phantom_cluster_n = sum(1 for c in dup.get("clusters", [])
                            if is_same_site(c))
    if phantom_cluster_n:
        w(f'<p class="sub appendix">{phantom_cluster_n} same-site scan '
          f'{count_word(phantom_cluster_n, "artifact", "artifacts")} '
          f'excluded — units that '
          f'described one code site, not copies; '
          f'{count_word(phantom_cluster_n, "it is", "they are")} not duplication '
          f'and {count_word(phantom_cluster_n, "carries", "carry")} no merge action.</p>')
    for c in dup.get("clusters", []):
        if is_same_site(c):
            continue      # a phantom never gets a "copies" card or a CTA
        # DISTINCT SITES on the card too — without this the same
        # file:line would render twice (plain + medoid) and the copies
        # label would count describers, contradicting the Scans finding for
        # the same cluster. The medoid's own member represents its site.
        by_site = {(m["file"], str(m.get("line"))): m
                   for m in distinct_sites(c)}
        for m in c.get("members") or []:
            if m["anchor"] == c["medoid"]:
                by_site[(m["file"], str(m.get("line")))] = m
        sites = list(by_site.values())
        w('<div class="card"><div class="hd">'
          f'<b>{esc(c["id"])}</b><span class="count">{len(sites)} '
          f'{count_word(len(sites), "copy", "copies")} · '
          f'similarity {esc(c["mean_similarity"])} · drift {esc(c["mean_drift"])}'
          "</span></div><ul class=\"members\">")
        for m in sites:
            tag = " (medoid)" if m["anchor"] == c["medoid"] else ""
            # ONE member, ruled on its own. A unit already carrying a human
            # ruling shows WHO ruled it, verbatim, and offers no control —
            # its word already stands.
            prior = ruled_by.get(m["anchor"])
            if m["anchor"] in ruled:
                ctl = ('<span class="ruledby">already ruled'
                       + (f' by {esc(prior)}' if prior else "")
                       + "</span>")
            else:
                ctl = ('<span class="unitrule">'
                       + _radio("units", m["anchor"],
                                [("keep", "keep", False),
                                 ("wrong", "wrong", False),
                                 ("defer", "leave to its group", True)],
                                slug)
                       + "</span>")
            w(f'<li><code>{esc(m["file"])}:{esc(m["line"])}</code> '
              f'<code>{esc(m["anchor"])}</code>{tag} '
              f'<span class="drift">drift {esc(m["drift"])}</span> {ctl}</li>')
        w("</ul>")
        w('<details class="safety-fold"><summary>if you later approve '
          'consolidating — the 4-step safety plan</summary>'
          + SAFETY_PLAN + '</details>')
        w("</div>")
    if not dup.get("clusters"):
        w('<p class="appendix">none found at the configured threshold</p>')

    w("<h2>Appendix — what the scan could not fingerprint</h2>")
    w('<div class="appendix">')
    # ALL exclusion buckets render — without the same_site bucket the
    # reader's only possible arithmetic (total − unanchored −
    # too_short) would contradict the fingerprinted count two sentences up.
    # Completeness here is what lets the page re-sum.
    for label, items in [("unanchored (hook not found in file)",
                          dup.get("unanchored", [])),
                         ("too short to fingerprint",
                          dup.get("too_short", [])),
                         ("described an already-fingerprinted site "
                          "(counted once, not a copy)",
                          dup.get("same_site", []))]:
        # a list, folded: hundreds of comma-run references in one unbroken
        # paragraph are unreadable as rendered
        if items:
            w(f"<details><summary>{esc(label)}: {len(items)}</summary>"
              '<ul class="members">')
            for a in items:
                w(f"<li><code>{esc(a)}</code></li>")
            w("</ul></details>")
        else:
            w(f"<p>{esc(label)}: none</p>")
    w("</div>")

    w('<button class="dl">Download rulings.json</button>')
    return "\n".join(out)
