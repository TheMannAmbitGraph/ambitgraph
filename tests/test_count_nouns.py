"""No shipped text builds a counted noun without its package's word chooser.

THE RULE. Wherever a number is printed beside a noun, a count of one reads the
noun, its verb and its pronoun in the singular, and every other count, zero
included, reads the plural. The number of the word is chosen in one place per
language and package:

  * page scripts (ambitgraph/omniscient_next/*.js, and the script text held in
    _init_js.py and shell.py): countNoun(number, one, many) for the number with
    its noun, countWord(number, one, many) for the word alone;
  * the ambitgraph package: explain.count_word(count, one, many);
  * the ambit_map package: registry.count_word(count, one, many) for a text
    built in code, and registry.inflect_counts for a template whose
    `noun(s)` marker is resolved before anyone reads it.

WHAT THIS GUARD READS. Every page script, and every non-test .py file of the
two shipped packages, ambitgraph/ and ambit_map/. Comments are blanked first
with the product's own symbols.blank_comments, so a comment that mentions a
counted noun is never a hit; in Python, string statements that stand alone (a
docstring) are blanked too, and in _init_js.py and shell.py the script comments
inside the Python strings that carry page script are blanked as well. In
Python, the seam between two string pieces, on one line or on consecutive
lines, joined by nothing or by `+`, is read as spaces, so `f"{n} more "`
followed by `f"rows"` reads "{n} more rows"; a line continued by a backslash
outside a string is read as going on.

WHAT IT CATCHES, as seven patterns over the blanked text (PATTERNS below). A
test for one is `== 1`, `=== 1`, `!= 1`, `!== 1`, `> 1`, `< 2`, `>= 2` or
`<= 1`, written either way round and in brackets or not.

  J1  a conditional keyed on a test for one, in script, that chooses between
      words or text constants:      n === 1 ? " site" : " sites",
      n > 1 ? "s" : "",  n === 1 ? one : many
  J2  a number joined with `+` to a string that names a fixed plural:
      n + " files",  str(n) + " more rows",  "<b>" + n + "</b> files",
      n + " " + "files",  n.toLocaleString() + " files"
  P1  a Python conditional keyed on a test for one that chooses between words
      or text constants:      "s" if n != 1 else "",  X_ONE if n == 1 else X_N,
      singular if n == 1 else plural,  ("file", "files")[n != 1]
  P2  a number placed in format text, or in a script template, beside a fixed
      plural:      f"{len(rows)} files",  "{n} lines",  "%d files",  `${n} rows`,
      "{} files".format(n),  "%(n)d files",  f"{n}&nbsp;files",  f"{n} Files"
  P3  a "(s)", "(es)", "(ies)" or "[s]" hedge, in any case, in a string a
      reader is shown:   "{n} file(s)",  "File(s).",  f"{noun}(s)",  noun + "(s)"
  P4  a plural made by appending a suffix to a word:    noun + "s",  f"{word}s",
      "%ss" % noun,  word.concat("s"),  noun + (plural ? "s" : "")
  P5  a Python conditional keyed on a flag named for the count:
      "were" if many else "was"

In J2 and P2 up to three words may stand between the number and the plural
("{n} pinned calls", "{n} new or changed-in-place units", "{n} Python files"),
but not a word that ends the noun phrase ("in", "is", "and", ...), and "of"
only in a partitive ("of its", "of the", "of your"). The plural is a word
ending in "s", lowercase or capitalised, or an irregular plural ("children").
The definitions of the choosers themselves (HELPERS) are exempt: choosing is
their job.

ALLOWED EXCEPTIONS live in tests/fixtures/count_noun_allow/, one file per
product file, named after it with "/" written as "__" and ".txt" appended, so
work on one product file never edits another file's list. Each line reads

    path | the source text matched | CLASS | evidence

The text is a piece of the hit's logical line (its source lines as the guard
reads them, string seams joined and runs of blanks read as one space) that
holds the whole matched text, its noun included, and the line covers every hit
of that file whose logical line holds it. CLASS is one of a closed list
(CLASSES), and each carries evidence the guard checks:

  PARTITIVE  the noun follows "of its", "of the", "of your" ... and names the
             whole set ("1 of its keys"), so it stays plural; the matched text
             holds that "of" and no number after it
  FLOOR2     the count can never be one; the evidence starts with `code`, a
             condition or an assignment with an operator in it, found on a
             line at most FLOOR_WINDOW lines above the hit, that guards the
             hit: an `if`, `elif`, `while` or `for` whose block holds the hit
             (and whose test is not a test for one), the `else` block of an
             `if` that tests for one, an `if` above whose branch returns,
             raises, breaks or continues, or the assignment of the value the
             match counts
  CAP        the count is a cap that is never one; the evidence starts either
             with `NAME = value`, a module constant assigned once, at column
             0, to a whole number other than one, and named within
             FLOOR_WINDOW lines of the hit, or with a guarding `code` as for
             FLOOR2
  COMPOUND   the noun is the first part of a hyphenated compound (a "-"
             follows it)
  KEYVALUE   the noun is a key of a key=value tally, not a word in a sentence
             (an "=" follows the noun)
  UNIT       the noun is a unit symbol with no plural; the evidence starts
             with `symbol`, one of UNIT_SYMBOLS, which ends the match
  INFLECTED  a template "(s)" marker resolved before it is read; the evidence
             starts with `module.function`, a function of ambit_map whose
             source holds both the constant that carries the marker and a call
             of inflect_counts, and every marked noun is one inflect_counts
             resolves (registry._COUNT_NOUNS), since it leaves any other
             marker visible
  NOTCOUNT   a conditional compares with one a value that is not a count (a
             level, an index, a position), so no number agrees with its words;
             the evidence starts with `expression`, the value compared, which
             the hit's line compares with 1, and which does not read as a
             count (no `n`, `count`, `len(`, `length` ... in it)
  VERB       the word after the number is the sentence's verb, not a noun it
             counts ("N={n} records a function"); the evidence starts with
             `word`, which ends the match and is followed on the line by its
             object's article or determiner ("a", "an", "the", "its" ...)
  SPELLED    a plural spelled from a word the code is handed, for a word that
             no table of noun pairs holds, and handed on as a fixed label or
             as the many-word of a chooser; the evidence starts with `name`,
             the variable the hit's line appends the suffix to (`name + "s"`,
             `{name}s`)
  STATEMENTS a conditional on a count chooses between two statements, or a
             note and nothing, not between one word's two numbers: neither
             branch text is a bare suffix, and no word of one is a word of
             the other with "s", "es" or "ies" added, or its partner of
             agreement ("is"/"are", "it"/"they" ...)

The guard fails on a line whose text no longer appears in its file or covers no
hit, on a class outside the list, and on evidence that does not hold.

THE GUARD PROVES ITSELF. SAMPLES holds small invented sources, one or more per
pattern, that the patterns must catch; CLEAN_SAMPLES holds helper calls,
labels, comments and look-alike words they must not take for a counted noun;
ALLOWED_SAMPLES holds one or more invented exceptions per class that the
allow mechanism must let pass, and the refused samples evidence it must not.
Each piece of a pattern has a sample that only it catches, so a pattern that
stops matching, or a piece of it that is lost, fails this file before it can
pass a tree it no longer reads.

RUNNING IT ON SOME FILES ONLY. Set COUNT_NOUN_FILES to a comma-separated list
of repository paths or folder prefixes, e.g.

    COUNT_NOUN_FILES=ambitgraph/shell.py,ambitgraph/omniscient_next/

and the tree tests run, and report, for those files only. The per-file tests
also carry the path in their id, so `-k ambitgraph/report.py` selects one file.

WHAT IT CANNOT SEE. It reads source text, so:
  * a noun chosen in one function and joined to its number in another (a
    one/label pair handed to a caller, a row's noun field, the singular noun
    handed to a phrase builder such as report.count_phrase, a noun returned
    by a call placed after the number) is invisible where the number is
    joined; only the choosing function, when it chooses inline, is a hit;
  * a tile or badge whose number and label are separate elements, or whose
    label is a fixed word drawn apart from the number, carries no number in
    the label's text (the Cockpit's count tiles); those need a rendered check
    at a count of one;
  * a template filled far from its text is read as its template: a constant
    with no number placeholder beside its noun is not a hit, and whether a
    template's caller can pass one is not known here;
  * a verb after a number with no noun ("{n} need your ruling"), a verb after
    the noun ("{n} files point"), a statement-form choice (an
    `if count == 1:` whose branches build two texts) and a noun after a
    number the patterns do not take for a count are not hits;
  * a number and a noun joined by a call (`" ".join([str(n), "files"])`,
    `[n, "files"].join(" ")`), by punctuation or a bracket between them
    (`n + ": files"`, "{n} new, changed files", "(all) files"), or after a
    bracketed sum (`(a + b) + " files"`); a suffix computed by arithmetic
    (`"s" * (n != 1)`); a word looked up by the count (`{1: "file"}.get(n)`);
    a test for one written another way (`n in (1,)`); and a "/s" hedge;
  * whether a count can really be one: FLOOR2 and CAP are claims, checked by
    where the guarding line stands against the hit, never by what its test
    computes;
  * text inside workflow scripts the engine emits is read as Python string
    text, and Markdown documents are not read at all.
"""
import ast
import os
import pathlib
import re

import pytest

from ambit_map import registry as _registry
from ambitgraph import symbols

ROOT = pathlib.Path(__file__).resolve().parent.parent
ALLOW_DIR = ROOT / "tests" / "fixtures" / "count_noun_allow"
PAGE_DIR = "ambitgraph/omniscient_next"
PACKAGES = ("ambitgraph", "ambit_map")
SCRIPT_IN_PYTHON = ("ambitgraph/omniscient_next/_init_js.py", "ambitgraph/shell.py")
FILTER_VARIABLE = "COUNT_NOUN_FILES"

# the choosers, by file and the name of the function, or of the module constant
# holding script text, that defines one; a hit inside one is the chooser at work.
# emit.py's constant is the countWord every emitted workflow script opens with:
# such a script runs alone and imports nothing, so it carries its own chooser
HELPERS = {
    "ambitgraph/omniscient_next/escape.js": ("countWord",),
    "ambitgraph/explain.py": ("count_word",),
    "ambitgraph/emit.py": ("_COUNT_WORD_JS",),
    "ambit_map/registry.py": ("count_word", "inflect_counts"),
}

CLASSES = ("PARTITIVE", "FLOOR2", "CAP", "COMPOUND", "KEYVALUE", "UNIT", "INFLECTED",
           "NOTCOUNT", "VERB", "SPELLED", "STATEMENTS")
FLOOR_WINDOW = 15
UNIT_SYMBOLS = ("ms", "px", "KB", "MB", "GB", "%")

# ---------------------------------------------------------------- the patterns

# words that end in "s" without being a plural noun: verbs, adverbs, pronouns
_NOT_PLURAL = ("as", "has", "was", "is", "this", "its", "us", "yes", "does", "plus",
               "thus", "always", "across", "perhaps", "unless", "besides", "sometimes",
               "whereas", "towards", "afterwards", "alias", "lens", "news", "series",
               "status", "gives", "goes", "makes", "takes", "means", "ours", "yours",
               "theirs", "hers", "his", "less", "nevertheless", "vs", "es",
               # verbs that follow a name in an error or a note ("{where} claims")
               "belongs", "breaks", "carries", "claims", "collides", "contains",
               "covers", "declares", "exists", "holds", "kills", "knows", "lies",
               "lists", "needs", "owns", "puts", "reads", "stands", "starts", "writes")
# plurals that do not end in "s"
_IRREGULAR = ("children", "people", "indices", "vertices", "matrices", "criteria")
# a lowercase or capitalised word ending in "s", but not a double s, nor a u or an
# i before the s, nor one of the above in any case; or an irregular plural
_PLURAL = (r"(?:(?!(?i:" + "|".join(_NOT_PLURAL) + r")\b)"
           r"[A-Za-z][a-z-]*s(?<!ss)(?<!us)(?<!is)|" + "|".join(_IRREGULAR) + r")\b")
# words that end a noun phrase, so a plural after one of them is not the number's noun
_PHRASE_ENDS = ("of", "in", "on", "at", "to", "from", "for", "and", "but", "is", "are",
                "was", "were", "be", "been", "the", "a", "an", "than", "by", "with",
                "that", "which", "if", "when", "it", "its", "this", "these", "those",
                "has", "have", "had", "not", "no", "per", "each", "every", "all", "any",
                "as", "so", "into", "onto", "over", "under", "after", "before")
# up to three words between the number and its noun, none of them a word that
# ends the phrase in any case, or a partitive's "of its"
_BETWEEN = (r"(?:(?:(?!(?i:" + "|".join(_PHRASE_ENDS) + r")\b)[A-Za-z][A-Za-z-]*\s+){0,3}?"
            r"(?:of\s+(?:its|their|the|this|these|those|your|our|his|her)\s+"
            r"(?:[a-z][\w-]*'s\s+)?)?)")
_QUOTE = "[\"'`]"
# what may stand between a number and its noun: blanks and the space entities,
# their escapes written once or, in script carried by a Python string, twice
_SPACE = r"(?:\s|&nbsp;|&#160;|\\{1,2}u00a0|\\{1,2}xa0)+"
# what may open a string before its noun: blanks, space entities and tags
_GAP = r"(?:\s|&nbsp;|&#160;|\\{1,2}u00a0|\\{1,2}xa0|</?[a-z]+>)*"

# a test for one, with the number on the right: == 1, === 1, != 1, !== 1, > 1,
# < 2, >= 2, <= 1 (never the `=` of a >=, <= or => before a 1, nor 1.5 or 10)
_ONE_RIGHT = (r"(?:(?<![<>=!])[!=]==?\s*1|>(?![=>])\s*1|(?<![<=])<(?![=<])\s*2|>=\s*2|<=\s*1)"
              r"\b(?![.\d])")
# the same test with the number on the left: 1 === n
_ONE_LEFT = r"(?<![\w.])1\s*[!=]==?(?!=)\s*[\w$.]+(?:\(\))?"
_ONE_TEST = re.compile(_ONE_RIGHT + "|" + _ONE_LEFT)
# a test that is true exactly where the count is one: == 1, === 1, <= 1, < 2
_ONE_TRUE = re.compile(r"(?<![<>=!])={2,3}\s*1\b(?![.\d])|<=\s*1\b|(?<![<=])<\s*2\b"
                       r"|(?<![\w.])1\s*={2,3}(?!=)")

# J1: a test for one, `?`, then a first or second branch that is a word: a
# string of words or a suffix, a text constant, or a variable named for a word
_ATOM = r"(?:\"[^\"\n]*\"|'[^'\n]*'|`[^`\n]*`|[\w$.]+(?:\[[^\]\n]*\])?)"
_J1 = re.compile(r"(?:" + _ONE_RIGHT + "|" + _ONE_LEFT + r")\s*\)?\s*\?\s*(?P<one>" + _ATOM
                 + r")(?:\s*:\s*(?P<many>" + _ATOM + r"))?")
_WORD_STRING = re.compile(r"[\"'`](?:|s|es|y|ies|(?![\w-]+:[\"'`])[^\"'`\n]*[A-Za-z]{2}[^\"'`\n]*)[\"'`]$")
_WORD_NAME = re.compile(r"^(?:[A-Z][A-Z0-9_]{2,}|[\w$.]*(?i:noun|kind|word|label|singular|plural)[\w$]*"
                        r"|one|many|single)$")
# J2: a count, `+`, then a string that opens on the count's plural noun, across
# blanks, entities, tags, and a `" " + "` seam
_J2 = re.compile(r"(?P<count>[\w$.\])\]]+)\s*(?P<plus>\+)\s*" + _QUOTE + _GAP
                 + r"(?:" + _QUOTE + r"\s*\+\s*" + _QUOTE + _GAP + r")?"
                 + _BETWEEN + r"(?P<noun>" + _PLURAL + r")")
# P1: a Python conditional, or a pair indexed by a test, choosing between words;
# the test for one is checked on `cond` and `pcond`
_PY_STRING = r"(?:\"[^\"\n]*\"|'[^'\n]*')"
_PY_ATOM = r"(?:" + _PY_STRING + r"|[A-Za-z_][\w.]*)"
_P1 = re.compile(r"(?P<one>" + _PY_ATOM + r")\s+if\s+(?P<cond>[^\n]*?)\s+else\s+(?P<many>"
                 + _PY_ATOM + r")"
                 r"|\(\s*(?P<pone>" + _PY_STRING + r")\s*,\s*(?P<pmany>" + _PY_STRING
                 + r")\s*\)\s*\[(?P<pcond>[^\]\n]*)\]")
# P2: `{expr} noun` in format text or a script template, `%d noun`, `%(key)d noun`
_P2 = re.compile(r"(?:\$?\{(?P<expr>[^{}\n]*)\}(?:\s*</[a-z]+>)?|%(?:\((?P<key>\w+)\))?[dis])"
                 + _SPACE + _BETWEEN + r"(?P<noun>" + _PLURAL + r")")
# P3: a hedge closing a word, a placeholder or a string, not a call such as
# len(s) (a call's name followed by "(s)" is a hedge only after a number)
_HEDGE = r"(?:\((?:es|s|ies)\)|\((?:ES|S|IES)\)|\[s\])"
_P3 = re.compile(r"(?:(?<![\w.$])(?!(?<![}\d] )(?:len|str|int|bool|repr|list|set|sorted|match|"
                 r"search|append|enumerate|map|any|all)\(s\))[A-Za-z][A-Za-z-]*|\}|[\"'`])"
                 + _HEDGE + r"(?![\w\[{]|\.\w)")
# P4: a suffix appended to a word: `+ "s"`, `{word}s`, `%ss`, `.concat("s")`,
# and `+ (flag ? "s" : "")`
_P4 = re.compile(r"\+\s*(?P<q1>[\"'`])(?:s|es)(?P=q1)"
                 r"|\$?\{(?P<expr>[^{}\n]*)\}e?s\b"
                 r"|%se?s\b"
                 r"|\.concat\(\s*(?P<q2>[\"'`])e?s(?P=q2)\s*\)"
                 r"|\+\s*\(\s*[\w$.!]+\s*\?\s*(?P<q3>[\"'`])(?:e?s)?(?P=q3)\s*:\s*"
                 r"(?P<q4>[\"'`])(?:e?s)?(?P=q4)\s*\)")
# P5: a conditional on a flag named for the count
_P5 = re.compile(r"\bif\s+(?:not\s+)?(?:many|plural|several|single|singular|multiple)\s+else\b")

PATTERNS = {"J1": _J1, "J2": _J2, "P1": _P1, "P2": _P2, "P3": _P3, "P4": _P4, "P5": _P5}


def _p4_anchor(match):
    """Where a P4 hit's suffix stands: its opening quote, or the match's last character."""
    for group in ("q2", "q3"):
        if match.group(group) is not None:
            return match.start(group)
    return match.end() - 1


# where a hit must sit inside a string for it to be text: the start of P2 and P3,
# the noun of J2, the suffix of P4; the conditionals are code and carry no anchor
_IN_STRING = {"J2": lambda m: m.start("noun"), "P2": lambda m: m.start(),
              "P3": lambda m: m.start(), "P4": _p4_anchor}

# an operand that reads as a count, even when it also names a word
_COUNTISH = re.compile(r"len\(|length|count|total|\bn\b|\bn_|_n\b|num|size|sum\(|\d|"
                       r"more|rest|hidden|shown|missing|sites|definers|_min\b", re.I)
# an operand that names a word, not a count, so the word after it is not counted
_NOT_A_COUNT = re.compile(r"name|kind|label|path|dir|title|lang|uid|word|noun|\bid\b|"
                          r"file\b|key\b|url|cmd|role|tag|type|text|head|line\b|"
                          r"note|msg|html|out\b|parts|prefix|suffix|![rsa]|\bwhere\b|"
                          r"\bwho\b|subject|\b[cgf]id\b|door|root|token|\bbad\b|\bgen\b|"
                          r"repo|value|stray|args\.|anchor|\bunit\b|\bext\b|folder", re.I)
# a placeholder whose value is a time, so an "s" after it is the unit of seconds,
# or a verb, so an "s" after it agrees with the verb's subject ("{A} {verb}s")
_TIMEISH = re.compile(r"sec|elapsed|took|dur|delay|time|wait|age|ms\b|^\s*t\s*$|\best\b|verb", re.I)
# a call whose value is the count its argument holds, so the argument is what is read;
# a call whose name holds count, fmt or num reads the same way
_COUNT_CALLS = ("len", "esc", "escMarkup", "fmt", "str", "String", "Number", "_num", "repr",
                "format", "max", "min", "round", "abs", "floor", "ceil")
# a method whose value is its receiver's count written out: n.toLocaleString()
_COUNT_METHODS = ("toLocaleString", "toFixed", "toString")
# a chooser call: its value is a word chosen by a count, not a count
_CHOOSER_CALL = re.compile(r"\s*(?:count_word|countWord|countNoun|word)\(")
# what may stand between two Python string pieces read as one text: blanks, a
# `+`, a backslash and one newline, then the second piece's prefix
_SEAM_GAP = re.compile(r"[ \t]*(?:\+[ \t]*)?(?:\\[ \t]*)?(?:\n[ \t]*)?(?:\+[ \t]*)?"
                       r"[rRfFbBuU]{0,2}(?=[\"'])")


def _reads_as_count(operand):
    """True when the expression before a noun reads as a count rather than a name.

    @param operand: the expression text before the noun (str)
    @return: whether the noun after it is counted by it (bool)
    """
    if not operand.strip() or ";" in operand or _CHOOSER_CALL.match(operand):
        return False
    if re.fullmatch(r"\s*[A-MO-Z]\s*", operand):
        return False                      # a single capital names a thing: "{A} imports {B}"
    if re.match(r"\s*[a-z][a-z-]*\s*:\s*\S", operand) and re.search(
            r"px\b|em\b|%|#|var\(|[a-z]-[a-z]", operand):
        return False                      # a style rule's body, not a placeholder
    if _COUNTISH.search(operand):
        return True
    return not _NOT_A_COUNT.search(operand)


def _operand_before(text, plus):
    """The expression that ends just before a `+`, a call read whole when it closes there.

    Logic: a name or member chain is taken as it stands; a call that closes
    right before the `+` is walked back to its opening bracket, and it reads
    as a count only through a call in _COUNT_CALLS, or one whose name holds
    count, fmt or num, whose arguments are then the operand, or through a
    method in _COUNT_METHODS, whose receiver and arguments are; any other
    call's value is not taken for a count.
    @param text: the source (str)
    @param plus: the offset of the `+` (int)
    @return: the operand's text, or "" when it is not a count (str)
    """
    end = plus
    while end > 0 and text[end - 1] in " \t\n":
        end -= 1
    if end and text[end - 1] == ")":
        depth, index = 0, end - 1
        while index >= 0:
            depth += {")": 1, "(": -1}.get(text[index], 0)
            if depth == 0:
                break
            index -= 1
        callee = re.search(r"[\w$.]*$", text[max(0, index - 40):index]).group(0)
        last = callee.split(".")[-1]
        arguments = text[index + 1:end - 1]
        if last in _COUNT_METHODS and "." in callee:
            return (callee.rsplit(".", 1)[0] + " " + arguments).strip()
        if last not in _COUNT_CALLS and not re.search(r"count|fmt|num", last, re.I):
            return ""
        return arguments
    return re.search(r"[\w$.\]\[]*$", text[max(0, end - 80):end]).group(0)


def _matches(text, in_string):
    """Every pattern hit in a whole blanked source.

    Logic: a J1 or P1 hit needs a branch that is a word, and P1 a test for one
    in its condition; a P2 or J2 hit needs an operand that reads as a count
    (an empty `{}` is a positional number); a P4 placeholder is a plural
    suffix only when it reads neither as a count nor as a time ("{secs}s");
    every text pattern needs its anchor inside a string. The matched text is
    returned whole, its runs of blanks read as one space.
    @param text: the source, comments blanked and string seams read as spaces (str)
    @param in_string: answers whether an offset of the source lies in a string literal (function)
    @return: (offset, end offset, pattern name, matched text) per hit (list)
    """
    found = []
    for name, pattern in PATTERNS.items():
        for match in pattern.finditer(text):
            groups = match.groupdict()
            if name in ("J1", "P1") and not any(
                    branch and (_WORD_STRING.match(branch) or _WORD_NAME.match(branch))
                    for branch in (groups.get(key) for key in ("one", "many", "pone", "pmany"))):
                continue
            if name == "P1" and not _ONE_TEST.search(groups["cond"] or groups["pcond"] or ""):
                continue
            operand = None
            if name == "P2":
                operand = groups["expr"] if groups["expr"] is not None else groups["key"]
                if operand is not None and not operand.strip():
                    operand = "0"
            elif name == "J2":
                operand = _operand_before(text, match.start("plus"))
            elif name == "P4" and groups["expr"] is not None:
                if _COUNTISH.search(groups["expr"]) or _TIMEISH.search(groups["expr"]):
                    continue
            if operand is not None and not _reads_as_count(operand):
                continue
            if name in _IN_STRING and not in_string(_IN_STRING[name](match)):
                continue
            found.append((match.start(), match.end(), name, " ".join(match.group(0).split())))
    return sorted(found)


def _string_mask(path, text):
    """A function answering whether an offset of the source lies inside a string literal.

    Logic: blank_comments keeps string literals and blank_code blanks them too,
    so an offset where the two views differ is inside a string, its quotes
    included. Blanking leaves a blank a blank, so in Python every blank and tab
    is first written as a mark character that no lexer rule reads: a blank
    inside a string is then blanked like any other character of it, and the
    blank between two string pieces is not. In a file of SCRIPT_IN_PYTHON the
    page script is itself a Python string, so its own strings are found the
    same way.
    @param path: the repository path, whose extension picks the grammar (str)
    @param text: the file's source (str)
    @return: the answering function (function)
    """
    syntax = "c-style" if path.endswith(".js") else "hash"
    if syntax == "hash":
        text = text.replace(" ", "\x01").replace("\t", "\x02")
    kept, code = symbols.blank_comments(text, syntax), symbols.blank_code(text, syntax)
    return lambda offset: 0 <= offset < len(kept) and kept[offset] != code[offset]


def _python_view(view, in_string):
    """The blanked Python source with each string seam and each line continuation read as spaces.

    Logic: a seam starts at a closing quote (inside a string, the next
    character outside), runs over blanks, an optional `+`, an optional
    backslash and one newline, and the next piece's prefix, all outside any
    string, and ends at an opening quote; its quotes, gap and prefix become
    spaces, newlines kept, so the two pieces read as one text. A backslash
    that ends a line outside a string becomes a space, so the statement reads
    as going on.
    @param view: the blanked source (str)
    @param in_string: answers whether an offset lies in a string literal (function)
    @return: the view with seams and continuations read as spaces (str)
    """
    chars = list(view)
    for index, char in enumerate(view):
        if char == "\\" and view[index + 1:index + 2] == "\n" and not in_string(index):
            chars[index] = " "
        if char not in "\"'" or not in_string(index) or in_string(index + 1):
            continue
        gap = _SEAM_GAP.match(view, index + 1)
        if gap is None or not in_string(gap.end()):
            continue
        if any(in_string(offset) for offset in range(gap.start(), gap.end())):
            continue
        for offset in range(index, gap.end() + 1):
            if chars[offset] != "\n":
                chars[offset] = " "
    return "".join(chars)


# ----------------------------------------------------------- reading the tree

def product_files():
    """The shipped files this guard reads, as repository paths in sorted order.

    @return: every page script, and every non-test .py of the two packages (list)
    """
    paths = set()
    for path in (ROOT / PAGE_DIR).glob("*.js"):
        paths.add(path.relative_to(ROOT).as_posix())
    for package in PACKAGES:
        for path in (ROOT / package).rglob("*.py"):
            rel = path.relative_to(ROOT).as_posix()
            if path.name.startswith("test_") or "/tests/" in "/" + rel:
                continue
            paths.add(rel)
    return sorted(paths)


def selected(paths):
    """The paths COUNT_NOUN_FILES names, or all of them when it is unset.

    @param paths: repository paths (iterable of str)
    @return: the paths equal to a listed entry or below a listed folder (list)
    """
    raw = os.environ.get(FILTER_VARIABLE, "").strip()
    if not raw:
        return list(paths)
    wanted = [entry.strip().rstrip("/") for entry in raw.split(",") if entry.strip()]
    return [path for path in paths
            if any(path == entry or path.startswith(entry + "/") for entry in wanted)]


def _offset(lines, row, col_bytes):
    """The character offset of an ast position, whose column counts UTF-8 bytes.

    @param lines: the source split after each newline, ends kept (list of str)
    @param row: the 1-based line (int)
    @param col_bytes: the byte column on that line (int)
    @return: the offset into the joined source (int)
    """
    head = sum(len(line) for line in lines[:row - 1])
    return head + len(lines[row - 1].encode("utf-8")[:col_bytes].decode("utf-8", "ignore"))


def _blank_range(chars, start, end):
    """Replace every character of chars[start:end] but a newline with a space."""
    for index in range(start, end):
        if chars[index] != "\n":
            chars[index] = " "


def blanked_python(text, path=""):
    """Python source with comments, string statements and, in script-carrying files, script comments blanked.

    Logic: blank_comments blanks the `#` comments; an expression statement that
    is only a string (a docstring) is blanked whole by its ast position; in a
    file of SCRIPT_IN_PYTHON every other string that spans lines is page script,
    so its body is blanked again as c-style text. Every blanking keeps length and
    newlines, so a line of the result is the same line of the file.
    @param text: the file's source (str)
    @param path: the file's repository path (str)
    @return: the blanked source (str)
    """
    text = symbols.blank_comments(text, "hash")
    lines = re.findall(r"[^\n]*\n|[^\n]+$", text)
    chars = list(text)
    tree = ast.parse(text)
    for node in ast.walk(tree):
        if (isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant)
                and isinstance(node.value.value, str)):
            _blank_range(chars, _offset(lines, node.lineno, node.col_offset),
                         _offset(lines, node.end_lineno, node.end_col_offset))
    if path in SCRIPT_IN_PYTHON:
        for node in ast.walk(tree):
            if (isinstance(node, (ast.Constant, ast.JoinedStr)) and node.lineno != node.end_lineno
                    and (isinstance(node, ast.JoinedStr) or isinstance(node.value, str))):
                start = _offset(lines, node.lineno, node.col_offset)
                end = _offset(lines, node.end_lineno, node.end_col_offset)
                opener = re.match(r"[rRbBfFuU]*(\"\"\"|'''|\"|')", "".join(chars[start:end]))
                if not opener or end - start < 2 * len(opener.group(0)):
                    continue
                inner_start = start + len(opener.group(0))
                inner_end = end - len(opener.group(1))
                inner = symbols.blank_comments("".join(chars[inner_start:inner_end]), "c-style")
                chars[inner_start:inner_end] = list(inner)
    return "".join(chars)


def blanked(path, text):
    """A product file's source with its comments blanked, line for line.

    @param path: the repository path, whose extension picks the grammar (str)
    @param text: the file's source (str)
    @return: the blanked source (str)
    """
    if path.endswith(".js"):
        return symbols.blank_comments(text, "c-style")
    return blanked_python(text, path)


def _helper_lines(path, text):
    """The 1-based lines that belong to a chooser's own definition in this file.

    Logic: in a page script a chooser is a top-level `function name(`; in
    Python it is a function of that name, or a module constant of that name
    whose value is the script text of a chooser.
    @param path: the repository path (str)
    @param text: the file's source (str)
    @return: the line numbers inside a chooser (set of int)
    """
    names = HELPERS.get(path, ())
    rows = set()
    if not names:
        return rows
    if path.endswith(".js"):
        for name in names:
            match = re.search(r"^function " + re.escape(name) + r"\(", text, re.M)
            if match:
                first = text.count("\n", 0, match.start()) + 1
                last = text.count("\n", 0, text.index("\n}", match.start()) + 1) + 1
                rows.update(range(first, last + 1))
        return rows
    tree = ast.parse(text)
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name in names:
            rows.update(range(node.lineno, node.end_lineno + 1))
    for node in tree.body:
        if (isinstance(node, ast.Assign) and len(node.targets) == 1
                and isinstance(node.targets[0], ast.Name) and node.targets[0].id in names
                and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str)):
            rows.update(range(node.lineno, node.end_lineno + 1))
    return rows


def _one_space(text):
    """The text with every run of blanks read as one space, ends stripped."""
    return " ".join(text.split())


def scan_text(path, text):
    """Every hit of the patterns in one file's source, the choosers' own lines left out.

    Logic: the hit's line is the line its match starts on; its logical line is
    every line the match spans, as the guard reads them (comments blanked,
    Python seams read as spaces), and its source text the same lines as
    written, each with every run of blanks read as one space.
    @param path: the repository path (str)
    @param text: the file's source (str)
    @return: (line, pattern name, matched text, logical line, source text) per hit (list)
    """
    skip = _helper_lines(path, text)
    in_string = _string_mask(path, text)
    view = blanked(path, text)
    if not path.endswith(".js"):
        view = _python_view(view, in_string)
    view_lines, source_lines = view.split("\n"), text.split("\n")
    hits = []
    for start, end, name, matched in _matches(view, in_string):
        row = view.count("\n", 0, start) + 1
        last = view.count("\n", 0, end) + 1
        if row not in skip:
            hits.append((row, name, matched, _one_space(" ".join(view_lines[row - 1:last])),
                         _one_space(" ".join(source_lines[row - 1:last]))))
    return hits


def scan_file(path):
    """Every hit in one product file of the tree.

    @param path: the repository path (str)
    @return: the hits, as scan_text gives them (list)
    """
    return scan_text(path, (ROOT / path).read_text(encoding="utf-8"))


# ---------------------------------------------------------- the allowed lines

def allow_file_for(path):
    """The allow file that holds the exceptions of one product file.

    @param path: the repository path (str)
    @return: the allow file's path, which may not exist (Path)
    """
    return ALLOW_DIR / (path.replace("/", "__") + ".txt")


def parse_allow(text, origin="allow"):
    """The exception lines of one allow file, each split into its four fields.

    @param text: the allow file's text (str)
    @param origin: a name for the file in error messages (str)
    @return: (line number, path, matched text, class, evidence) per line (list)
    @raise AssertionError: on a line without four non-empty fields
    """
    rows = []
    for number, raw in enumerate(text.split("\n"), start=1):
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        fields = [field.strip() for field in raw.split(" | ")]
        assert len(fields) == 4 and all(fields), (
            "%s:%d is not `path | text | CLASS | evidence`: %r" % (origin, number, raw))
        rows.append((number, fields[0], fields[1], fields[2], fields[3]))
    return rows


def _covers(snippet, hit):
    """True when an allow line's text holds the hit's whole match and sits in the hit's logical line or source text."""
    text = _one_space(snippet)
    return (text in hit[3] or text in hit[4]) and hit[2] in text


# a line that leaves its branch: the rest of the block is not reached past it
_EXIT = re.compile(r"\b(?:return|raise|continue|break|throw)\b")
# a line that opens a block guarded by a test, in Python or in script
_HEADER = re.compile(r"\s*(?:\}\s*)?(?:if|elif|else\s+if|while|for)\b")
# the line that opens the `else` block of an if
_ELSE = re.compile(r"\s*(?:\}\s*)?else\b(?!\s*if)")
# FLOOR2 and CAP code holds a test, a keyword of one, or an assignment
_HAS_OPERATOR = re.compile(r"[<>]|[!=]=|\band\b|\bor\b|\bnot\b|&&|\|\||!|\bif\b|\bfor\b|"
                           r"\bwhile\b|=")
# a CAP's module constant: NAME = a whole number
_CONSTANT = re.compile(r"([A-Z_][A-Z0-9_]*)\s*=\s*(\d+)$")
# what follows a verb before its object
_OBJECT_START = r"\s+(?:a|an|the|its|their|this|that|these|those|no|every|each|one)\b"


def _indent(line):
    """The number of blanks a line starts with."""
    return len(line) - len(line.lstrip())


def _block_end(lines, start):
    """The index of the first line past the block lines[start] opens: the next non-blank line indented no deeper."""
    base = _indent(lines[start])
    index = start + 1
    while index < len(lines) and (not lines[index].strip() or _indent(lines[index]) > base):
        index += 1
    return index


def _guard_problem(lines, row, code, matched):
    """Why no line at most FLOOR_WINDOW lines above the hit that holds `code` guards it, or None when one does.

    Logic: a line holding the code guards the hit when it is an `if`, `elif`,
    `while` or `for` whose block holds the hit (an `if` on the hit's own line
    included) and whose code is not a test for one; when it is an `if` whose
    code tests for one and the hit sits in its `else` block; when it is an
    `if` above the hit whose branch leaves (the exit on its own line, or as
    its block's last line); or when it assigns a name the hit's match uses.
    Blocks are read by indentation, in Python and in script alike.
    @param lines: the file's blanked lines (list of str)
    @param row: the hit's 1-based line (int)
    @param code: the quoted code (str)
    @param matched: the hit's matched text (str)
    @return: the problem, or None (str or None)
    """
    if not _HAS_OPERATOR.search(code):
        return "`%s` holds no test, keyword or assignment" % code
    hit = row - 1
    one = _ONE_TRUE.search(code)
    inside_one = False
    for index in range(hit, max(-1, hit - FLOOR_WINDOW - 1), -1):
        line = lines[index]
        if code not in line:
            continue
        header = _HEADER.match(line)
        if index == hit:
            if header and not one:
                return None
            continue
        end = _block_end(lines, index)
        if header and hit < end:
            if not one:
                return None
            inside_one = True
            continue
        if header and end < len(lines) and _ELSE.match(lines[end]) and \
                _indent(lines[end]) == _indent(line) and end < hit < _block_end(lines, end):
            if one:
                return None
            continue
        body = [seen for seen in lines[index + 1:end] if seen.strip()]
        if header and end <= hit and (_EXIT.search(line) or (body and _EXIT.match(body[-1].strip()))):
            return None
        assigned = re.match(r"\s*(?:const|let|var)?\s*([\w$.]+)\s*=(?!=)", line)
        if assigned and not header and re.search(
                r"(?<![\w$.])" + re.escape(assigned.group(1)) + r"(?![\w$])", matched):
            return None
    if inside_one:
        return "`%s` tests for one, and the hit sits inside the branch it guards" % code
    return "`%s` is on no line within %d lines above line %d that guards it" % (
        code, FLOOR_WINDOW, row)


# words whose singular and plural forms are different words
_AGREEMENT = (("is", "are"), ("was", "were"), ("has", "have"), ("does", "do"), ("it", "they"),
              ("it", "them"), ("its", "their"), ("this", "these"), ("that", "those"))


def _statements_problem(matched):
    """Why a conditional's two branch texts may be one word's two numbers, or None when they are two statements.

    Logic: the first and the last quoted text of the match are its branches;
    neither may be a bare suffix, and no word of one may be a word of the
    other with "s", "es" or "ies" for "y" added, or its partner in _AGREEMENT.
    @param matched: the hit's matched text (str)
    @return: the problem, or None (str or None)
    """
    texts = ["".join(groups) for groups in
             re.findall(r"\"([^\"\n]*)\"|'([^'\n]*)'|`([^`\n]*)`", matched)]
    if len(texts) < 2:
        return "the match holds no two branch texts"
    first, second = texts[0], texts[-1]
    if any(text.strip() in ("s", "es", "y", "ies") for text in (first, second)):
        return "a branch is a bare suffix"
    pairs = {frozenset(pair) for pair in _AGREEMENT}

    def numbers_of(one, other):
        return other in (one + "s", one + "es", one[:-1] + "ies") or frozenset((one, other)) in pairs

    for one in re.findall(r"[a-z]+", first.lower()):
        for other in re.findall(r"[a-z]+", second.lower()):
            if one != other and (numbers_of(one, other) or numbers_of(other, one)):
                return "%r and %r are one word's two numbers" % (one, other)
    return None


def _constant_problem(blanked_text, row, line, code):
    """Why a CAP's `NAME = value` is not the module's one assignment of a cap named near the hit, or None.

    @param blanked_text: the file's blanked source (str)
    @param row: the hit's 1-based line (int)
    @param line: the hit's logical line (str)
    @param code: the quoted `NAME = value` (str)
    @return: the problem, or None (str or None)
    """
    name, value = _CONSTANT.match(code).groups()
    assignments = [match for match in re.finditer(r"^" + name + r"\s*=(?!=)\s*(.*)$", blanked_text, re.M)]
    if len(assignments) != 1 or assignments[0].group(1).strip() != value:
        return "CAP `%s` is not the module's one assignment of %s" % (code, name)
    if int(value) == 1:
        return "CAP `%s` is a cap of one" % code
    lines = blanked_text.split("\n")
    near = lines[max(0, row - 1 - FLOOR_WINDOW):row + FLOOR_WINDOW]
    if not any(re.search(r"\b" + name + r"\b", seen) for seen in near):
        return "CAP constant %s is not named within %d lines of line %d" % (name, FLOOR_WINDOW, row)
    assigned_row = blanked_text.count("\n", 0, assignments[0].start()) + 1
    if not _indent(lines[row - 1]) and assigned_row > row:
        return "CAP constant %s is assigned below the module-level line %d that reads it" % (name, row)
    return None


def _quoted(evidence):
    """The `code` an evidence field starts with, or None when it starts with none."""
    match = re.match(r"`([^`]+)`", evidence)
    return match.group(1) if match else None


def _constant_above(source_lines, row):
    """The module constant whose assignment holds the given 1-based line, or None.

    Logic: walks up from the line through the continuation lines of one
    assignment (each indented, or opening on a quote or a bracket) to the line
    that starts at column 0; that line names the constant when it reads
    `NAME = ...` in capitals.
    """
    for index in range(row - 1, -1, -1):
        line = source_lines[index]
        match = re.match(r"([A-Z][A-Z0-9_]*)\s*=", line)
        if match:
            return match.group(1)
        if line[:1].strip() and not re.match(r"[\"')\]]", line):
            return None
    return None


def _function_source(module, function):
    """The source of one top-level or nested function of an ambit_map module, or None."""
    target = ROOT / "ambit_map" / (module.replace(".", "/") + ".py")
    if not target.exists():
        return None
    text = target.read_text(encoding="utf-8")
    for node in ast.walk(ast.parse(text)):
        if isinstance(node, ast.FunctionDef) and node.name == function:
            return ast.get_source_segment(text, node)
    return None


def evidence_problem(entry, hits, text, blanked_text):
    """What is wrong with one allow line against its file, or None when it holds.

    @param entry: (line number, path, matched text, class, evidence) (tuple)
    @param hits: the file's hits, as scan_text gives them (list)
    @param text: the file's source (str)
    @param blanked_text: the same source blanked (str)
    @return: a sentence naming the problem, or None (str or None)
    """
    _, path, snippet, cls, evidence = entry
    if cls not in CLASSES:
        return "class %s is not one of %s" % (cls, ", ".join(CLASSES))
    if snippet not in text and not any(_one_space(snippet) in hit[3] for hit in hits):
        return "the text %r no longer appears in %s" % (snippet, path)
    covered = [hit for hit in hits if _covers(snippet, hit)]
    if not covered:
        return "the text %r covers no hit of the guard in %s" % (snippet, path)
    source_lines = text.split("\n")
    blank_lines = blanked_text.split("\n")
    code = _quoted(evidence)
    for row, _, matched, line, _ in covered:
        if cls in ("FLOOR2", "CAP"):
            if code is None:
                return "%s evidence must start with the `code` that holds the count" % cls
            if cls == "CAP" and _CONSTANT.match(code):
                problem = _constant_problem(blanked_text, row, line, code)
            else:
                problem = _guard_problem(blank_lines, row, code, matched)
            if problem:
                return "%s evidence: %s" % (cls, problem)
        elif cls == "PARTITIVE":
            if not re.search(r"\bof\s+(?:its|their|the|this|these|those|your|our|his|her)\s"
                             r"[^{}+\d]*$", matched):
                return "PARTITIVE match %r holds no `of its` (or the like) before its noun" % matched
        elif cls == "COMPOUND":
            if not re.search(re.escape(matched) + r"-", line):
                return "COMPOUND match %r is not followed by a hyphen" % matched
        elif cls == "KEYVALUE":
            if not re.search(re.escape(matched) + r"=", line):
                return "KEYVALUE match %r is not followed by `=`" % matched
        elif cls == "UNIT":
            if code not in UNIT_SYMBOLS or not matched.endswith(" " + code):
                return "UNIT evidence must start with `symbol`, one of %s, that ends the match" % (
                    ", ".join(UNIT_SYMBOLS),)
        elif cls == "NOTCOUNT":
            if code is None or not re.search(re.escape(code) + r"\s*[!=]==?\s*1\b", line):
                return "NOTCOUNT evidence must start with the `expression` the line compares with 1"
            if _COUNTISH.search(code):
                return "NOTCOUNT expression `%s` reads as a count" % code
        elif cls == "VERB":
            if code is None or not re.search(r"(?<![\w-])" + re.escape(code) + r"$", matched):
                return "VERB evidence must start with the `word` that ends the match"
            if not re.search(re.escape(matched) + _OBJECT_START, line):
                return "VERB word `%s` is not followed by its object's article" % code
        elif cls == "SPELLED":
            if code is None or not re.fullmatch(r"[\w$.]+", code) or not re.search(
                    r"(?<![\w$.])" + re.escape(code) + r"\s*\+\s*[\"'`]e?s[\"'`]|\{"
                    + re.escape(code) + r"\}e?s\b", line):
                return "SPELLED evidence must start with the `name` the line appends the suffix to"
        elif cls == "STATEMENTS":
            problem = _statements_problem(matched)
            if problem:
                return "STATEMENTS: " + problem
        elif cls == "INFLECTED":
            if not path.startswith("ambit_map/") or code is None or "." not in code:
                return "INFLECTED evidence must start with `module.function` of ambit_map"
            body = _function_source(*code.rsplit(".", 1))
            constant = _constant_above(source_lines, row)
            if body is None:
                return "INFLECTED evidence names no function %s" % code
            if (constant is None or not re.search(r"\b" + constant + r"\b", body)
                    or "inflect_counts(" not in body):
                return "INFLECTED: %s does not pass constant %s through inflect_counts" % (
                    code, constant)
            unresolved = [noun for noun in re.findall(r"([A-Za-z][\w-]*)\((?:es|s)\)", matched)
                          if noun.lower() not in _registry._COUNT_NOUNS]
            if unresolved:
                return "INFLECTED: inflect_counts leaves the marker of %s visible" % (
                    ", ".join(unresolved),)
    return None


def allowed(hit, entries):
    """True when an allow line covers the hit: its text holds the match and sits in the hit's line."""
    return any(_covers(snippet, hit) for _, _, snippet, _, _ in entries)


def entries_for(path):
    """The allow lines of one product file, read from its own allow file."""
    target = allow_file_for(path)
    if not target.exists():
        return []
    return parse_allow(target.read_text(encoding="utf-8"), target.name)


def open_hits(path):
    """The hits of one product file that no allow line covers.

    @param path: the repository path (str)
    @return: the uncovered hits (list)
    """
    entries = entries_for(path)
    return [hit for hit in scan_file(path) if not allowed(hit, entries)]


# ------------------------------------------------- the guard proves itself

# small invented sources, each with the pattern it must raise
SAMPLES = (
    ("J1", "sample.js", 'const text = count + (count === 1 ? " site" : " sites");'),
    ("J1", "sample.js", "const verb = left !== 1 ? 'are' : 'is';"),
    ("J1", "sample.js", "const zero = nodes.length === 1 ? NONE_FOUND_ONE : NONE_FOUND;"),
    ("J1", "sample.js", 'const label = total === 1 ? first : "others";'),
    ("J1", "sample.js", 'out += count + (count === 1 ?\n  " box is" :\n  " boxes are");'),
    ("J2", "sample.js", 'const text = "used in " + row.copies.length + " files";'),
    ("J2", "sample.js", "out.push('+' + hidden + ' more rows');"),
    ("J2", "sample.js", "log('read: ' + n + ' input samples');"),
    ("J2", "sample.py", "line = str(count) + ' entries'"),
    ("P1", "sample.py", 'word = f"{n} box{\'es\' if n != 1 else \'\'}"'),
    ("P1", "sample.py", "template = LEAD_ONE if n == 1 else LEAD_N"),
    ("P1", "sample.py", 'verb = "has" if len(rows) == 1 else "have"'),
    ("P2", "sample.py", 'note = f"{len(rows)} rows were read"'),
    ("P2", "sample.py", 'TEMPLATE = "{n} lines in {k} sections"'),
    ("P2", "sample.py", 'note = "%d boxes" % count'),
    ("P2", "sample.py", "html = f'<b>{total}</b> entries'"),
    ("P2", "sample.py", 'note = f"{len(rows)} pinned sample entries"'),
    ("P2", "sample.py", 'note = (f"{n} more "\n        f"rows are kept")'),
    ("P2", "sample.js", "const text = `${rows.length} rows`;"),
    ("P3", "sample.py", 'note = f"{n} entry(s) skipped"'),
    ("P3", "sample.py", 'note = "%d box(es)" % n'),
    ("P4", "sample.js", 'const plural = noun + "s";'),
    ("P4", "sample.py", 'heading = f"{word}s"'),
    ("P5", "sample.py", 'verb = "were" if many else "was"'),
    # J1: a bracketed, reversed or inequality test, a non-strict test, a
    # suffix pair, and branches held in variables that name words
    ("J1", "sample.js", 'const text = n + ((n === 1) ? " file" : " files");'),
    ("J1", "sample.js", 'const text = n + (1 === n ? " file" : " files");'),
    ("J1", "sample.js", 'const text = n + (n > 1 ? " files" : " file");'),
    ("J1", "sample.js", 'const text = n + (n < 2 ? " file" : " files");'),
    ("J1", "sample.js", "const text = (n == 1) ? 'file' : 'files';"),
    ("J1", "sample.js", 'const text = n + (n == 1 ? " file" : " files");'),
    ("J1", "sample.js", 'const text = "file" + (n === 1 ? "" : "s");'),
    ("J1", "sample.js", 'const text = "file" + (n > 1 ? "s" : "");'),
    ("J1", "sample.js", 'const text = n + " " + (n === 1 ? one : many);'),
    ("J1", "sample.js", "const text = n === 1 ? singularText : pluralText;"),
    ("J1", "sample.js", 'const text = n + " " + (n === 1 ? headNoun : tailNoun);'),
    # P1: a bracketed, reversed or inequality test, variables that name words,
    # a pair indexed by the test, a line continued with a backslash
    ("P1", "sample.py", 'word = "files" if n > 1 else "file"'),
    ("P1", "sample.py", 'word = "file" if n < 2 else "files"'),
    ("P1", "sample.py", 'word = "file" if (n == 1) else "files"'),
    ("P1", "sample.py", 'word = "file" if 1 == n else "files"'),
    ("P1", "sample.py", "word = one if n == 1 else many"),
    ("P1", "sample.py", "word = singular if count == 1 else plural"),
    ("P1", "sample.py", 'word = noun if n == 1 else "entries"'),
    ("P1", "sample.py", 'word = first if n == 1 else "entries"'),
    ("P1", "sample.py", 'word = ("file", "files")[n != 1]'),
    ("P1", "sample.py", 'word = "file" if n == 1 \\\n    else "files"'),
    ("P1", "sample.py", 'verb = "are" if n > 1 else "is"'),
    ("P1", "sample.py", 'word = noun + ("s" if n > 1 else "")'),
    ("P5", "sample.py", 'verb = "are" if multiple else "is"'),
    # P2 and J2: other format forms, a capital placeholder or word, a seam on
    # one line, a space entity, a tag, a count from a call, an irregular plural
    ("P2", "sample.py", 'note = "{} files".format(n)'),
    ("P2", "sample.py", 'note = "%i files" % n'),
    ("P2", "sample.py", 'note = "%(n)d files" % {"n": n}'),
    ("P2", "sample.py", 'note = f"{N} files"'),
    ("P2", "sample.py", 'note = f"{n} Files"'),
    ("P2", "sample.py", 'note = f"{n} Python files"'),
    ("P2", "sample.py", 'note = f"more than {LIMIT} base OR combinations"'),
    ("P2", "sample.py", 'note = f"{n} " + "files"'),
    ("P2", "sample.py", 'note = f"{n}" " files"'),
    ("P2", "sample.py", 'note = f"{fmt(n)}&nbsp;files"'),
    ("P2", "sample.py", 'note = f"{n}\\u00a0files"'),
    ("P2", "sample.py", 'note = f"{n} children"'),
    ("P2", "sample.py", 'note = f"{len(names)} names"'),
    ("J2", "sample.js", 'const text = N + " files";'),
    ("J2", "sample.js", 'const text = total + " JS files";'),
    ("J2", "sample.js", 'const text = count + " " + "files";'),
    ("J2", "sample.js", 'const text = count + "&nbsp;files";'),
    ("J2", "sample.js", 'const text = "<b>" + count + "</b> files";'),
    ("J2", "sample.js", 'const text = count.toLocaleString() + " files";'),
    ("J2", "sample.js", 'const text = Math.max(a, b) + " files";'),
    ("J2", "sample.js", 'const text = fmtCount(n) + " files";'),
    ("J2", "sample.js", 'const text = escMarkup(n) + " files";'),
    ("J2", "ambitgraph/shell.py", 'SCRIPT = """\nconst text = count + "\\\\u00a0files";\n"""'),
    ("J2", "sample.py", 'note = repr(n) + " files"'),
    ("J2", "sample.py", 'note = format(n, ",") + " files"'),
    # P3: a hedge before punctuation, on a word that names a call, in
    # capitals, after a placeholder or a joined noun, and the (ies) and [s] forms
    ("P3", "sample.py", 'note = f"{n} file(s)."'),
    ("P3", "sample.py", 'note = f"{n} file(s), read"'),
    ("P3", "sample.py", 'note = "{n} match(es)"'),
    ("P3", "sample.py", 'note = f"{n} list(s) read"'),
    ("P3", "sample.py", 'note = f"{n} File(s)"'),
    ("P3", "sample.py", 'note = "%d FILE(S)" % n'),
    ("P3", "sample.py", 'note = f"{n} {noun}(s)"'),
    ("P3", "sample.py", 'note = f"{n} entr(ies)"'),
    ("P3", "sample.py", 'note = f"{n} file[s]"'),
    ("P3", "sample.js", 'const text = count + " " + noun + "(s)";'),
    ("P3", "sample.js", "const text = `${count} ${noun}(s)`;"),
    # P4: any word's placeholder, the %s and {} forms, concat, a chosen suffix
    ("P4", "sample.py", 'heading = f"{thing}s"'),
    ("P4", "sample.py", 'heading = f"{unit}s"'),
    ("P4", "sample.py", 'heading = "%ss" % noun'),
    ("P4", "sample.py", 'heading = "{}s".format(noun)'),
    ("P4", "sample.js", 'const plural = word.concat("s");'),
    ("P4", "sample.js", 'const plural = noun + (plural ? "s" : "");'),
    ("P4", "sample.js", 'const plural = noun + "es";'),
)

# words and shapes the patterns must not take for a counted noun
CLEAN_SAMPLES = (
    ("sample.js", 'const text = countNoun(rows.length, "row", "rows");'),
    ("sample.js", 'const text = countNoun(n, "file", "files") + " " + countWord(n, "matches", "match");'),
    ("sample.js", "const width = n === 1 ? 0 : 4;"),
    ("sample.js", 'const head = "FILES " + total;'),
    ("sample.js", 'const text = name + " files are read";'),
    ("sample.js", 'const text = count + " is the total";'),
    ("sample.js", '// n === 1 ? " site" : " sites" in a comment'),
    ("sample.py", 'note = "%d %s" % (n, count_word(n, "row", "rows"))'),
    ("sample.py", "size = big if len(rows) == 1 else small"),
    ("sample.py", 'note = f"{name} files are read"'),
    ("sample.py", 'note = f"{n} class was read"'),
    ("sample.py", 'note = f"{n} in all rows"'),
    ("sample.py", "# f\"{n} rows\" in a comment"),
    ("sample.py", 'def f():\n    """Return f"{n} rows" as a docstring would."""\n    return 1'),
    ("sample.py", 'note = f"{secs}s"'),
    ("sample.js", "const width = n > 1 ? 4 : 0;"),
    ("sample.js", "const pick = n === 1 ? big : small;"),
    ("sample.py", "pad = 4 if n > 1 else 0"),
    # a plural word outside any string, after a string that ends on a count and
    # a `+`, and after a set literal: code, not text
    ("sample.py", 'pick = "n +" or rows'),
    ("sample.py", "seen = {n}\nrows = []"),
    # a word a chooser picked, and a verb, after a placeholder
    ("sample.py", "note = f\"from {count_word(n, 'its', 'their')} artifacts\""),
    ("sample.py", 'note = f"{lev} order puts the rulings first"'),
    # a single capital other than N names a thing ("{A} imports {B}"); a verb
    # inflected for its subject; seconds after a time
    ("sample.py", 'SENTENCE = "{A} imports {B} at line {n}"'),
    ("sample.py", 'SENTENCE = "{A} {verb}s the table"'),
    ("sample.py", 'note = f"it took {t}s, about {est}s"'),
)

# one invented exception per class: (class, source, allow line's text, evidence)
ALLOWED_SAMPLES = (
    ("PARTITIVE", 'head = f"{missing} of its rows carry no owner"',
     "{missing} of its rows", "the rows of one record, named as the whole set"),
    ("FLOOR2", 'if len(matches) > 1:\n    note = f"{len(matches)} owners named one entry"',
     "{len(matches)} owners", "`len(matches) > 1` the note is written only for two or more"),
    ("CAP", 'LIMIT = 5\nnote = f"at most {LIMIT} entries are shown"',
     "{LIMIT} entries", "`LIMIT = 5` the cap is a fixed five"),
    ("COMPOUND", 'tag = f"{n} files-wide sweep"', "{n} files", "a compound adjective"),
    ("KEYVALUE", 'tally = f"{n} rows=" + str(n)', "{n} rows", "a key of a tally"),
    ("UNIT", 'took = f"{elapsed} ms"', "{elapsed} ms", "`ms` milliseconds have no plural"),
    ("NOTCOUNT", 'label = "first row" if level == 1 else "later row"',
     '"first row" if level == 1 else "later row"', "`level` the row's depth, not a count"),
    ("STATEMENTS", 'tail = " — one body, two names" if len(hooks) > 1 else " — in both places"',
     '" — one body, two names" if len(hooks) > 1 else " — in both places"',
     "the branches say two different things about the copies"),
    ("SPELLED", 'text = count_word(n, singular, f"{singular}s")', "{singular}s",
     "`singular` the noun a caller hands in, whose plural takes an s"),
    ("FLOOR2", 'if len(m) == 1:\n    return m[0]\nnote = f"{len(m)} owners named one entry"',
     "{len(m)} owners", "`len(m) == 1` returns the lone match above, so the note names two or more"),
    ("FLOOR2", 'if len(rows) > 1:\n    note = (f"{len(rows)} "\n            f"owners named it")',
     "{len(rows)} owners", "`len(rows) > 1` the note is written only for two or more"),
    ("CAP", 'def note():\n    return f"at most {LIMIT} entries are shown"\nLIMIT = 5',
     "{LIMIT} entries", "`LIMIT = 5` the module's cap, a fixed five"),
    ("VERB", 'note = f"the pin at N={n} records a function"', "{n} records",
     "`records` the sentence's verb, followed by its object"),
    ("SPELLED", 'pair = [kind, kind + "s"]', 'kind + "s"',
     "`kind` a kind the payload names, which no table of noun pairs holds"),
)


@pytest.mark.parametrize("name,path,source", SAMPLES,
                         ids=["%s-%d" % (sample[0], i) for i, sample in enumerate(SAMPLES)])
def test_each_pattern_catches_its_invented_sample(name, path, source):
    """Each pattern raises a hit on a small invented source of its shape, so a pattern that stops matching fails here."""
    raised = {hit[1] for hit in scan_text(path, source + "\n")}
    assert name in raised, "pattern %s did not catch %r (raised %r)" % (name, source, raised)


@pytest.mark.parametrize("path,source", CLEAN_SAMPLES,
                         ids=["clean-%d" % i for i in range(len(CLEAN_SAMPLES))])
def test_no_pattern_takes_a_helper_call_a_label_or_a_comment_for_a_counted_noun(path, source):
    """A helper call, a label before its number, a word that only ends in "s", a comment and a docstring raise no hit."""
    assert scan_text(path, source + "\n") == []


def test_the_choosers_own_definitions_raise_no_hit():
    """The choice inside countWord and count_word is the chooser's job, not an inline choice."""
    for path in HELPERS:
        rows = _helper_lines(path, (ROOT / path).read_text(encoding="utf-8"))
        assert rows, "no chooser found in %s" % path
        assert not [hit for hit in scan_file(path) if hit[0] in rows]


@pytest.mark.parametrize("cls,source,snippet,evidence", ALLOWED_SAMPLES,
                         ids=[sample[0] for sample in ALLOWED_SAMPLES])
def test_each_exception_class_lets_its_invented_sample_pass(cls, source, snippet, evidence):
    """An allow line of each class covers its invented hit and its evidence holds there.

    Logic: the sample is scanned and its hit premised; then the allow line must
    cover every hit it names and evidence_problem must find nothing wrong.
    """
    text = source + "\n"
    hits = scan_text("sample.py", text)
    entry = (1, "sample.py", snippet, cls, evidence)
    covered = [hit for hit in hits if _covers(snippet, hit)]
    assert covered, ("premise: the sample raises a hit the line covers", hits)
    assert evidence_problem(entry, hits, text, blanked("sample.py", text)) is None
    assert all(allowed(hit, [entry]) for hit in covered)


def test_the_inflected_class_holds_on_the_greeting_the_map_resolves():
    """INFLECTED holds on the map's greeting, which orchestrate.greeting passes through inflect_counts, and on no other function."""
    path = "ambit_map/registry.py"
    text = (ROOT / path).read_text(encoding="utf-8")
    hits = scan_text(path, text)
    entry = (1, path, "{files} file(s)", "INFLECTED", "`orchestrate.greeting` resolves it")
    assert evidence_problem(entry, hits, text, blanked(path, text)) is None
    wrong = (1, path, "{files} file(s)", "INFLECTED", "`orchestrate.main` resolves it")
    assert evidence_problem(wrong, hits, text, blanked(path, text)) is not None


@pytest.mark.parametrize("cls,snippet,source,evidence", (
    ("FLOOR2", "{len(rows)} owners", 'note = f"{len(rows)} owners named it"', "`len(rows) > 1` claimed"),
    ("CAP", "{LIMIT} entries", 'note = f"at most {LIMIT} entries are shown"', "`LIMIT = 5` claimed"),
    ("NOTACLASS", "{n} rows", 'note = f"{n} rows"', "claimed"),
    ("UNIT", "{n} rows", 'note = f"{n} rows"', "`ms` claimed"),
    ("PARTITIVE", "{n} rows", 'note = f"{n} rows"', "claimed"),
    ("KEYVALUE", "{n} rows", 'note = f"{n} rows"', "claimed"),
    ("COMPOUND", "{n} rows", 'note = f"{n} rows"', "claimed"),
    ("INFLECTED", "{n} row(s)", 'NOTE = "{n} row(s)"', "`orchestrate.greeting` claimed"),
    ("NOTCOUNT", "{n} rows", 'note = f"{n} rows"', "`n` claimed"),
    ("FLOOR2", "{len(m)} module-level entries",
     'if len(m) == 1:\n    raise E(f"{len(m)} module-level entries")', "`len(m) == 1` claimed"),
    ("FLOOR2", "{len(m)} owners", 'if len(m) > 1:\n    pass\nnote = f"{len(m)} owners"',
     "`len(m) > 1` claimed"),
    ("FLOOR2", "{n} files", 'if n:\n    note = f"{n} files"', "`n` claimed"),
    ("CAP", "{LIMIT} entries", 'LIMIT = 5\nLIMIT = 1\nnote = f"at most {LIMIT} entries"',
     "`LIMIT = 5` claimed"),
    ("NOTCOUNT", '"file" if n == 1 else "files"', 'w = "file" if n == 1 else "files"',
     "`n` claimed"),
    ("KEYVALUE", "{n} files", 'note = f"total={n} files were read"', "claimed"),
    ("INFLECTED", "{n} struct(s)", 'UNIT_STORY_CLASSES = "{n} struct(s)"',
     "`registry.unit_story` claimed"),
    ("VERB", "{n} records", 'note = f"{n} records were read"', "`records` claimed"),
    ("SPELLED", 'noun + "s"', 'plural = noun + "s"', "`word` claimed"),
    ("STATEMENTS", '"file" if n == 1 else "files"', 'w = "file" if n == 1 else "files"', "claimed"),
    ("STATEMENTS", '" it is" if n == 1 else " they are"', 'w = " it is" if n == 1 else " they are"',
     "claimed"),
), ids=["FLOOR2", "CAP", "NOTACLASS", "UNIT", "PARTITIVE", "KEYVALUE", "COMPOUND", "INFLECTED",
        "NOTCOUNT", "FLOOR2-inside-the-one-branch", "FLOOR2-after-a-block-that-goes-on",
        "FLOOR2-no-comparison", "CAP-reassigned", "NOTCOUNT-a-count", "KEYVALUE-equals-apart",
        "INFLECTED-unregistered-noun", "VERB-no-object", "SPELLED-other-word",
        "STATEMENTS-one-noun", "STATEMENTS-agreeing-words"])
def test_an_exception_whose_evidence_does_not_hold_is_refused(cls, snippet, source, evidence):
    """A class outside the list, and evidence that is absent or wrong, is a problem the guard names."""
    path = "ambit_map/sample.py"
    text = source + "\n"
    hits = scan_text(path, text)
    assert [hit for hit in hits if _covers(snippet, hit)], ("premise: the sample raises a hit", hits)
    assert evidence_problem((1, path, snippet, cls, evidence), hits, text, blanked(path, text))


def test_a_stale_exception_is_refused():
    """An allow line whose text no longer appears, or that covers no hit, is a problem the guard names."""
    text = 'note = countNoun(n, "row", "rows")\n'
    hits = scan_text("sample.py", text)
    gone = (1, "sample.py", "{n} rows", "COMPOUND", "a compound")
    assert "no longer appears" in evidence_problem(gone, hits, text, text)
    idle = (1, "sample.py", '"rows"', "COMPOUND", "a compound")
    assert "covers no hit" in evidence_problem(idle, hits, text, text)


def test_an_exception_covers_only_a_hit_whose_whole_match_it_holds():
    """A text that sits in the hit's line without its match, or holds only the count of a noun on the next line, covers nothing."""
    text = 'note = f"{n} rows were read"\n'
    hits = scan_text("sample.py", text)
    assert hits, "premise: the sample raises a hit"
    assert not allowed(hits[0], [(1, "sample.py", "were read", "COMPOUND", "claimed")])
    text = 'note = (f"{len(rows)} "\n        f"owners named it")\n'
    hits = scan_text("sample.py", text)
    assert hits, "premise: the sample raises a hit"
    assert not allowed(hits[0], [(1, "sample.py", "{len(rows)}", "FLOOR2", "claimed")])
    assert allowed(hits[0], [(1, "sample.py", "{len(rows)} owners", "FLOOR2", "claimed")])


def test_the_emitted_scripts_chooser_is_a_named_chooser():
    """The countWord an emitted workflow script opens with is listed with the choosers, so its choice is exempt by name."""
    path = "ambitgraph/emit.py"
    rows = _helper_lines(path, (ROOT / path).read_text(encoding="utf-8"))
    assert rows, "no chooser found in %s" % path


def test_the_filter_selects_listed_files_and_folders():
    """COUNT_NOUN_FILES keeps the paths it names or holds below a named folder, and nothing else."""
    paths = ["ambitgraph/shell.py", "ambitgraph/omniscient_next/graph.js", "ambit_map/cli.py"]
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv(FILTER_VARIABLE, "ambitgraph/omniscient_next/, ambit_map/cli.py")
        assert selected(paths) == paths[1:]
        patch.setenv(FILTER_VARIABLE, "ambitgraph/omniscient_next")
        assert selected(paths) == paths[1:2]
        patch.setenv(FILTER_VARIABLE, "ambitgraph/shell")
        assert selected(paths) == []
        patch.delenv(FILTER_VARIABLE)
        assert selected(paths) == paths


# ------------------------------------------------------------- the real tree

def test_the_guard_reads_every_page_script_and_both_packages():
    """The population holds every page script, the script-carrying Python files and modules of both packages."""
    files = product_files()
    assert "ambitgraph/omniscient_next/escape.js" in files
    assert set(SCRIPT_IN_PYTHON) <= set(files)
    assert "ambit_map/registry.py" in files and "ambitgraph/report.py" in files
    assert not [path for path in files if path.split("/")[0] not in PACKAGES]
    assert not [path for path in files if "/test_" in path]


def test_every_allow_file_belongs_to_a_product_file_and_names_only_it():
    """An allow file is named after a product file and each of its lines names that same file."""
    owner = {allow_file_for(path).name: path for path in product_files()}
    problems = []
    for target in sorted(ALLOW_DIR.glob("*.txt")) if ALLOW_DIR.exists() else ():
        path = owner.get(target.name)
        if path is None:
            problems.append("%s names no product file" % target.name)
            continue
        for number, named, _, _, _ in parse_allow(target.read_text(encoding="utf-8"), target.name):
            if named != path:
                problems.append("%s:%d names %s" % (target.name, number, named))
    assert not problems, problems


@pytest.mark.parametrize("path", selected(product_files()))
def test_every_exception_of_the_file_still_holds(path):
    """Each allow line of this file still appears, covers a hit, has a listed class and holds its evidence."""
    entries = entries_for(path)
    if not entries:
        return
    text = (ROOT / path).read_text(encoding="utf-8")
    hits = scan_text(path, text)
    blanked_text = blanked(path, text)
    problems = []
    for entry in entries:
        problem = evidence_problem(entry, hits, text, blanked_text)
        if problem:
            problems.append("%s:%d %s" % (allow_file_for(path).name, entry[0], problem))
    assert not problems, "\n".join(problems)


@pytest.mark.parametrize("path", selected(product_files()))
def test_no_counted_noun_is_built_without_the_helper(path):
    """Every hit in this file is a counted noun built inline; route it through the chooser or list an exception."""
    hits = open_hits(path)
    assert not hits, "counted nouns built without the helper in %s: %d\n%s" % (
        path, len(hits), "\n".join("  %s:%d  %s  %s" % (path, row, name, matched)
                                   for row, name, matched, _, _ in hits))
