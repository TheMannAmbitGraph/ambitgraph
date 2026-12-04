"""The page scripts' counted words, read at counts of zero, one and two.

Every sentence, label and badge a page script builds around a count chooses
its noun, verb and pronoun by that count: the singular at exactly one, the
plural at every other count, zero included. These pins run the shipped
scripts in node and read the text each one builds at those counts, so a
sentence that reads "1 files", or "0 file", fails here by name.

HOW EACH TEXT IS REACHED. The served modules are loaded whole, in the order
the producer serves them. A class method runs on an instance made from its
own prototype, carrying only the fields that method reads; a function nested
inside a module's closure (the Whole map's floor notes, the charts' call
chips, the object card's sentence about unknown bases) is sliced out of the
served source by its own braces, read on the source with its strings and
comments blanked, and run beside the module constants it names; the object
card's rows are read from ObjectCard.measure; the class diagram's index and
class pages are drawn by a ClassDiagram built over a payload the real engine
wrote for a small invented codebase.

Each case names its text, the JavaScript that builds it, and the words it
must read. A case whose build throws reads "THREW" and the message, so a
harness gap fails as itself rather than as a wrong word.

They skip where node is absent, as the other page-script pins do.
"""
import json
import re

import pytest

import jsexec
from ambitgraph import omniscient_next, symbols
from ambitgraph.config import ScanConfig
from ambitgraph.pipeline import advance

ISO_OPEN, ISO_CLOSE = "⁨", "⁩"

# the functions nested in a module's closure that the cases call, by module
NESTED = {
    "charts.js": ("callChips",),
    "objectcard.js": ("unknownAdds",),
    "wholemap.js": ("listWords", "isolate", "inboundNote", "undrawnNote", "sharedNameNote",
                    "refusedNote", "hiddenFunctionsNote", "hiddenStubsNote"),
}
# the module constants those nested functions read, by module
CONSTANTS = {"wholemap.js": ("INBOUND_FILES_NAMED",)}


def nested_function(source, name):
    """The whole text of one function declared anywhere in a script, nested or not.

    Logic: the declaration is found on the script with its strings and
    comments blanked, so a word inside a string is never taken for it; its
    parameter list is walked to the closing parenthesis, then its body to the
    brace that closes the first one after it, counting brackets on the same
    blanked view, which keeps every offset of the original.
    @param source: the script (str)
    @param name: the function's name (str)
    @return: the declaration, from `function` to its closing brace (str)
    @raise AssertionError: when the script declares no function of that name
    """
    view = symbols.blank_code(source, "c-style")
    match = re.search(r"\bfunction " + re.escape(name) + r"\s*\(", view)
    assert match, "no function %s in the served script" % name
    depth, index = 0, match.end() - 1
    for index in range(match.end() - 1, len(view)):
        depth += {"(": 1, ")": -1}.get(view[index], 0)
        if depth == 0:
            break
    start = view.index("{", index)
    depth = 0
    for end in range(start, len(view)):
        depth += {"{": 1, "}": -1}.get(view[end], 0)
        if depth == 0:
            return source[match.start():end + 1]
    raise AssertionError("function %s never closes" % name)


def module_constant(source, name):
    """The one-line `const NAME = value;` declaration of a module constant, as written."""
    match = re.search(r"\bconst " + re.escape(name) + r"\s*=[^;\n]*;", source)
    assert match, "no constant %s in the served script" % name
    return match.group(0)


# the Filter panel's count, at a number matching (%d) of a total (%d)
FILTER = ("(function () { const panel = bare(FilterPanel, {_count: {innerHTML: ''}, _opts: {"
          "context: () => 'g', targets: {g: {_filterStats: () => ({match: %d, total: %d, "
          "one: 'file', label: 'files'})}}}}); panel._refreshCount(); return panel._count.innerHTML; })()")
# the "+N more" line under one folder's column of (%d) ports, four of which are drawn
PORTS = ("IV._portColumn([{folder: 'pkg', ports: Array.from({length: %d}, (_, index) => "
         "({fileIdx: 0, lines: []}))}], 200).items.filter(item => item.cls === 'iv-more')"
         ".map(item => item.label).join('|')")
# the sentence about functions with no Diagram: the rows (%s) and the refusals counted (%s)
UNPLACED = ("(function () { const rows = %s; "
            "return LIB._unplacedWords({shapes: {}, shapes_refused: %s}, rows); })()")
# the texts of one object card whose kind (%s) lists (%s) of a length (%d), each
# entry built by (%s), the texts holding the given words (%s) kept
CARD = ("texts(ObjectCard.measure({kind: '%s', name: 'Shape', def_line: 1, unit: 'a.ts', "
        "%s: Array.from({length: %d}, (_, index) => %s)}, 300, true, {}))"
        ".filter(text => (' ' + text + ' ').indexOf(' %s ') >= 0).join('|')")
FIELD, VALUE = "({name: 'f' + index})", "'v' + index"

# the scripts the cases run, each a JavaScript expression that answers a string
CASES = (
    # ---- the Inside view's badge on a function whose name several definitions share
    ("iv-badge-ambiguous-1", "IV._fnBadge({ambiguous_definers: 1})", "name in 1 file"),
    ("iv-badge-ambiguous-2", "IV._fnBadge({ambiguous_definers: 2})", "name in 2 files"),
    # ---- the Library's sentence about the same name
    ("lib-ambiguous-1",
     "LIB._fnCallerParts({name: 'go', callers: [], ambiguous_definers: 1}, {}).join('')",
     '<div class="lb-fn-callers">Its name is defined in 1 file, so a call by that name '
     'alone is not linked to it.</div>'),
    ("lib-ambiguous-2",
     "LIB._fnCallerParts({name: 'go', callers: [], ambiguous_definers: 2}, {}).join('')",
     '<div class="lb-fn-callers">Its name is defined in 2 files, so a call by that name '
     'alone is not linked to any of them.</div>'),
    # ---- a kind the page holds no words for reads its own name at one, and at every
    # other count its plural: "es" after a final s, sh, ch, x or z, "ies" in place
    # of a y that follows a consonant, "s" after any other ending; the heading of
    # an unknown family, a label drawn before its number, is that same plural
    ("cd-kinds-unknown-1", "CD._kindCounts([{row: {kind: 'widget'}}])", "1 widget"),
    ("cd-kinds-unknown-2", "CD._kindCounts([{row: {kind: 'widget'}}, {row: {kind: 'widget'}}])",
     "2 widgets"),
    ("cd-kinds-unknown-s-1", "CD._kindCounts([{row: {kind: 'alias'}}])", "1 alias"),
    ("cd-kinds-unknown-s", "CD._kindCounts([{row: {kind: 'alias'}}, {row: {kind: 'alias'}}])",
     "2 aliases"),
    ("cd-kinds-unknown-sh-ch-x-z",
     "CD._kindCounts(['mesh', 'mesh', 'patch', 'patch', 'box', 'box', 'waltz', 'waltz']"
     ".map(kind => ({row: {kind}})))",
     "2 meshes, 2 patches, 2 boxes and 2 waltzes"),
    ("cd-kinds-unknown-mixed", "CD._kindCounts([{row: {kind: 'alias'}}, {row: {kind: 'widget'}}])",
     "1 alias and 1 widget"),
    # ---- the record the Python object scan reports, a fifth kind of box
    ("cd-kinds-record-1", "CD._kindCounts([{row: {kind: 'record'}}])", "1 record"),
    ("cd-kinds-record-2", "CD._kindCounts([{row: {kind: 'record'}}, {row: {kind: 'record'}}])",
     "2 records"),
    ("cd-kinds-every-scan-kind",
     "CD._kindCounts(['class', 'class', 'interface', 'interface', 'type', 'type', 'enum', 'enum',"
     " 'record', 'record'].map(kind => ({row: {kind}})))",
     "2 classes, 2 interfaces, 2 types, 2 enums and 2 records"),
    ("cd-kinds-unknown-y",
     "CD._kindCounts(['property', 'property', 'key', 'key'].map(kind => ({row: {kind}})))",
     "2 properties and 2 keys"),
    ("lib-family-unknown", "LIB._familyNoun('widget')", "Widgets"),
    ("lib-family-unknown-s", "LIB._familyNoun('alias')", "Aliases"),
    ("lib-family-unknown-sh-ch-x-z",
     "['mesh', 'patch', 'box', 'waltz'].map(family => LIB._familyNoun(family)).join(' ')",
     "Meshes Patches Boxes Waltzes"),
    ("lib-family-unknown-y", "['property', 'key'].map(family => LIB._familyNoun(family)).join(' ')",
     "Properties Keys"),
    # ---- the Inside view's footer speaks of one connection alone: no "each", and "it is" or
    # "it is not" where several connections read "N of them"
    ("iv-footer-1", "IV._footer({visible: [{kind: 'calls'}], totalWallPairs: 1, drawnWallPairs: 0}, true)",
     "<div class=\"iv-footer\">1 connection drawn, from this page's own data · it is not "
     "matched by name · 1 caller/callee pair in this file's own data is not drawn here "
     "(folder-port cap, or no single function to credit)</div>"),
    ("iv-footer-1-named", "IV._footer({visible: [{kind: 'named'}], totalWallPairs: 0, drawnWallPairs: 0}, false)",
     "<div class=\"iv-footer\">1 connection drawn, from this page's own data · it is matched by name</div>"),
    # ---- the one rule both of them read their plural from
    ("plural-of-each-ending",
     "['widget', 'alias', 'mesh', 'patch', 'box', 'waltz', 'property', 'key'].map(pluralOf).join(' ')",
     "widgets aliases meshes patches boxes waltzes properties keys"),
)

# texts that already read rightly at every count, pinned as they read
PINS = (
    # ---- charts.js: a function's call chips, the word before its lines
    ("charts-chips-0", "NESTED.callChips({calls: []})",
     '<div class="ch-none">This function calls nothing.</div>'),
    ("charts-chips-1", "NESTED.callChips({calls: [{name: 'go', line: 3}]})",
     '<div class="ch-chips"><span class="ch-chip" style="border-left-color:C">go'
     '<i>1 call · line 3</i></span></div>'),
    ("charts-chips-2", "NESTED.callChips({calls: [{name: 'go', line: 3}, {name: 'go', line: 7}]})",
     '<div class="ch-chips"><span class="ch-chip" style="border-left-color:C">go'
     '<i>2 calls · lines 3, 7</i></span></div>'),
    # ---- classdiagram.js: the unread Python files
    ("cd-unread-1", "bare(ClassDiagram, {data: {unread_python_files: 1}})._unreadPython()('records')",
     "1 Python file could not be read, so records in it are not known"),
    ("cd-unread-2", "bare(ClassDiagram, {data: {unread_python_files: 2}})._unreadPython()('records')",
     "2 Python files could not be read, so records in them are not known"),
    ("cd-unread-0", "bare(ClassDiagram, {data: {unread_python_files: 0}})._unreadPython()", "null"),
    # ---- classdiagram.js: the index heading, each kind counted
    ("cd-kinds-0", "CD._kindCounts([])", "No classes"),
    ("cd-kinds-1", "CD._kindCounts([{row: {kind: 'class'}}])", "1 class"),
    ("cd-kinds-2", "CD._kindCounts([{row: {kind: 'class'}}, {row: {kind: 'class'}}])", "2 classes"),
    ("cd-kinds-mixed",
     "CD._kindCounts(['interface', 'interface', 'type', 'enum', 'enum', 'interface', 'enum']"
     ".map(kind => ({row: {kind}})))",
     "3 interfaces, 1 type and 3 enums"),
    ("cd-kinds-one-each",
     "CD._kindCounts(['class', 'interface', 'type', 'enum'].map(kind => ({row: {kind}})))",
     "1 class, 1 interface, 1 type and 1 enum"),
    # ---- classdiagram.js: the record rule's shared keys
    ("cd-rule-keys-1",
     "CD._admissionWords({rule: 'r', thresholds: {min_keys: 3, min_reads: 2, keys_for_a_read: 1, "
     "min_builds: 2, read_widely: 3}})[1]",
     "The count of functions reading it is an upper bound: without type inference, two shapes "
     "that share 1 key can each collect the other's readers."),
    ("cd-rule-keys-2",
     "CD._admissionWords({rule: 'r', thresholds: {min_keys: 3, min_reads: 2, keys_for_a_read: 2, "
     "min_builds: 2, read_widely: 3}})[1]",
     "The count of functions reading it is an upper bound: without type inference, two shapes "
     "that share 2 keys can each collect the other's readers."),
    ("cd-rule-keys-0",
     "CD._admissionWords({rule: 'r', thresholds: {min_keys: 3, min_reads: 2, keys_for_a_read: 0, "
     "min_builds: 2, read_widely: 3}})[1]",
     "The count of functions reading it is an upper bound: without type inference, two shapes "
     "that share 0 keys can each collect the other's readers."),
    # ---- classdiagram.js: a held class that could not be placed
    ("cd-holds-0",
     "CD._holdsNote({answering: 0, unit: 'a.ts', holder: {row: {name: 'Box'}}, field: 'lid', name: 'Lid'})",
     "<div class=\"cd-note\">Box&#39;s field lid holds Lid, which could not be placed: no object row "
     "in a.ts answers to that name, so no arrow is drawn.</div>"),
    ("cd-holds-1",
     "CD._holdsNote({answering: 1, unit: 'a.ts', holder: {row: {name: 'Box'}}, field: 'lid', name: 'Lid'})",
     "<div class=\"cd-note\">Box&#39;s field lid holds Lid, which could not be placed: 1 object row "
     "in a.ts answers to that name, so no arrow is drawn.</div>"),
    ("cd-holds-2",
     "CD._holdsNote({answering: 2, unit: 'a.ts', holder: {row: {name: 'Box'}}, field: 'lid', name: 'Lid'})",
     "<div class=\"cd-note\">Box&#39;s field lid holds Lid, which could not be placed: 2 object rows "
     "in a.ts answer to that name, so no arrow is drawn.</div>"),
    # ---- filterpanel.js: the Filter's count of what matches
    ("filter-0", FILTER % (0, 3), "<b>0</b> of 3 files match"),
    ("filter-1", FILTER % (1, 1), "<b>1</b> of 1 file matches"),
    ("filter-2", FILTER % (2, 3), "<b>2</b> of 3 files match"),
    # ---- insideview.js: a port line, its rows, the footer and a folder's overflow
    ("iv-port-a-1", "IV._portLineText({fileIdx: 0, grade: 'a', sites: 1, callers: ['go']})",
     "b.py — 1 site"),
    ("iv-port-a-2", "IV._portLineText({fileIdx: 0, grade: 'a', sites: 2, callers: ['go']})",
     "b.py — 2 sites"),
    ("iv-port-b-2", "IV._portLineText({fileIdx: 0, grade: 'b', sites: 2, callers: ['go', 'run']})",
     "b.py — 2 sites, several functions"),
    ("iv-rows-a-1", "IV._outboundRows({grade: 'a', sites: 1}, 200).join('|')", "1 site"),
    ("iv-rows-a-2", "IV._outboundRows({grade: 'a', sites: 2}, 200).join('|')", "2 sites"),
    ("iv-rows-b-2", "IV._outboundRows({grade: 'b', sites: 2}, 200).join('|')",
     "2 sites,|several functions"),
    ("iv-rows-e-0", "IV._outboundRows({grade: 'e', sites: 0}, 200).join('|')", "0 sites, not traced"),
    ("iv-rows-e-1", "IV._outboundRows({grade: 'e', sites: 1}, 200).join('|')", "1 site, not traced"),
    ("iv-footer-0", "IV._footer({visible: [], totalWallPairs: 0, drawnWallPairs: 0}, false)",
     "<div class=\"iv-footer\">0 connections drawn, each from this page's own data · 0 of them "
     "matched by name</div>"),
    ("iv-footer-2",
     "IV._footer({visible: [{kind: 'calls'}, {kind: 'named'}], totalWallPairs: 2, drawnWallPairs: 0}, true)",
     "<div class=\"iv-footer\">2 connections drawn, each from this page's own data · 1 of them "
     "matched by name · 2 caller/callee pairs in this file's own data are not drawn here "
     "(folder-port cap, or no single function to credit)</div>"),
    ("iv-more-files-1", PORTS % 5, "+1 more file"),
    ("iv-more-files-2", PORTS % 6, "+2 more files"),
    # ---- library.js: a function used inside its own file
    ("lib-inside-0", "LIB._insideLine({inside: {sites: 0}})", ""),
    ("lib-inside-1", "LIB._insideLine({inside: {sites: 1}})",
     '<div class="lb-fn-inside">Used once inside this file.</div>'),
    ("lib-inside-2", "LIB._insideLine({inside: {sites: 2}})",
     '<div class="lb-fn-inside">Used 2 times inside this file.</div>'),
    # ---- library.js: the functions that carry no Diagram
    ("lib-unplaced-0", UNPLACED % ("[]", "{}"), ""),
    ("lib-unplaced-1", UNPLACED % ("[{line: 1}]", "{}"),
     "1 of this file's functions carries no Diagram, because the scan recorded no structure at "
     "its line."),
    ("lib-unplaced-2", UNPLACED % ("[{line: 1}, {line: 2}]", "{}"),
     "2 of this file's functions carry no Diagram, because the scan recorded no structure at "
     "their lines."),
    ("lib-unplaced-refused-1", UNPLACED % ("[{line: 1}]", "{same_name: 1}"),
     "1 of this file's functions carries no Diagram; the scan set aside 1 measured structure it "
     "could not match to one function for certain: 1 of a name bound more than once in one scope."),
    ("lib-unplaced-refused-2", UNPLACED % ("[{line: 1}, {line: 2}]", "{same_name: 1, orphan: 1}"),
     "2 of this file's functions carry no Diagram; the scan set aside 2 measured structures it "
     "could not match to one function for certain: 1 of a name bound more than once in one "
     "scope, 1 naming no function this scan listed."),
    # ---- library.js: a call to a name the file defines more than once
    ("lib-group-1",
     "LIB._fnCallerParts({name: 'go', sites: 1, callers: [[0, 1]], same_name_lines: [3, 9]}, {})[0]",
     '<div class="lb-fn-callers">1 site in 1 file calls <span class="lb-mono">go</span>, which '
     'this file defines 2 times (lines 3, 9) — the scan cannot tell which.</div>'),
    ("lib-group-2",
     "LIB._fnCallerParts({name: 'go', sites: 2, callers: [[0, 2]], same_name_lines: [3, 9]}, {})[0]",
     '<div class="lb-fn-callers">2 sites in 1 file call <span class="lb-mono">go</span>, which '
     'this file defines 2 times (lines 3, 9) — the scan cannot tell which.</div>'),
    ("lib-short-name",
     "LIB._fnCallerParts({name: 'go', short_name_min: 4}, {})[0]",
     '<div class="lb-fn-callers">Calls to names shorter than 4 characters are not traced, so no '
     'callers are listed for this one.</div>'),
    # ---- library.js: a family's heading word
    ("lib-family-objects", "LIB._familyNoun('objects')", "Objects"),
    ("lib-family-functions", "LIB._familyNoun('functions')", "Functions"),
    # ---- objectcard.js: the sentence about bases outside the scanned code
    ("oc-unknown-0", "NESTED.unknownAdds([])",
     "What it adds is unknown: a base up its chain is outside the scanned code and may declare "
     "its members."),
    ("oc-unknown-1", "NESTED.unknownAdds([{name: 'Base', via: null}])",
     "What it adds is unknown: Base is outside the scanned code and may declare its members."),
    ("oc-unknown-2", "NESTED.unknownAdds([{name: 'Base', via: null}, {name: 'Root', via: 'Base'}])",
     "What it adds is unknown: Base; Root, a base of Base, are outside the scanned code and may "
     "declare its members."),
    # ---- objectcard.js: the card's capped lists and its count badge
    ("oc-fields-more-1", CARD % ("record", "fields", 9, FIELD, "more"), "+1 more field"),
    ("oc-fields-more-2", CARD % ("record", "fields", 10, FIELD, "more"), "+2 more fields"),
    ("oc-class-fields-more-1", CARD % ("class", "fields", 9, FIELD, "more"), "+1 more field"),
    ("oc-class-fields-more-2", CARD % ("class", "fields", 10, FIELD, "more"), "+2 more fields"),
    ("oc-interface-fields-more-2", CARD % ("interface", "fields", 10, FIELD, "more"), "+2 more fields"),
    ("oc-members-more-1", CARD % ("enum", "values", 9, VALUE, "more"), "+1 more member"),
    ("oc-members-more-2", CARD % ("enum", "values", 10, VALUE, "more"), "+2 more members"),
    ("oc-values-more-1", CARD % ("type", "values", 9, VALUE, "more"), "+1 more value"),
    ("oc-values-more-2", CARD % ("type", "values", 10, VALUE, "more"), "+2 more values"),
    ("oc-members-badge-1", CARD % ("enum", "values", 1, VALUE, "member"), "1 member"),
    ("oc-members-badge-2", CARD % ("enum", "values", 2, VALUE, "members"), "2 members"),
    ("oc-values-badge-1", CARD % ("type", "values", 1, VALUE, "allowed value"), "1 allowed value"),
    ("oc-values-badge-2", CARD % ("type", "values", 2, VALUE, "allowed values"), "2 allowed values"),
    # ---- wholemap.js: a floor's notes
    ("wm-inbound-0", "NESTED.inboundNote([], 1)", "null"),
    ("wm-inbound-1", "NESTED.inboundNote([{callers: [[0, 1]]}], 1)",
     "The scan recorded 1 call into this function from another file: 1 from ⁨a.py⁩."),
    ("wm-inbound-2", "NESTED.inboundNote([{callers: [[0, 1]]}, {callers: [[1, 1]]}], 2)",
     "The scan recorded 2 calls into these functions from other files: 1 from ⁨a.py⁩ "
     "and 1 from ⁨b.py⁩."),
    ("wm-inbound-rest-1", "NESTED.inboundNote([{callers: [[0, 3], [1, 2], [3, 1], [4, 1]]}], 1)",
     "The scan recorded 7 calls into this function from other files: 3 from ⁨a.py⁩, "
     "2 from ⁨b.py⁩, 1 from ⁨d.py⁩ and +1 more file."),
    ("wm-inbound-rest-2",
     "NESTED.inboundNote([{callers: [[0, 3], [1, 2], [3, 1], [4, 1], [2, 1]]}], 1)",
     "The scan recorded 8 calls into this function from other files: 3 from ⁨a.py⁩, "
     "2 from ⁨b.py⁩, 1 from ⁨d.py⁩ and +2 more files."),
    ("wm-undrawn-0", "NESTED.undrawnNote({module: 0, sameName: 0, noBox: 0})", "null"),
    ("wm-undrawn-1", "NESTED.undrawnNote({module: 1, sameName: 0, noBox: 0})",
     "No solid line is drawn for 1 call the scan recorded inside this file: 1 from module-level "
     "code."),
    ("wm-undrawn-2", "NESTED.undrawnNote({module: 1, sameName: 1, noBox: 0})",
     "No solid line is drawn for 2 calls the scan recorded inside this file: 1 from module-level "
     "code and 1 from a name this file defines more than once."),
    ("wm-shared-0", "NESTED.sharedNameNote(0, 0)", "null"),
    ("wm-shared-1-0", "NESTED.sharedNameNote(1, 0)",
     "No line is drawn for 1 call the scan recorded in this file to a name the file defines more "
     "than once, since the scan cannot tell which definition it reaches."),
    ("wm-shared-2-0", "NESTED.sharedNameNote(2, 0)",
     "No line is drawn for 2 calls the scan recorded in this file to a name the file defines more "
     "than once, since the scan cannot tell which definition each one reaches."),
    ("wm-shared-0-1", "NESTED.sharedNameNote(0, 1)",
     "No line is drawn for 1 call the scan recorded in this file to a name the file defines more "
     "than once, since a call written on an object is matched by name only."),
    ("wm-shared-1-1", "NESTED.sharedNameNote(1, 1)",
     "No line is drawn for 2 calls the scan recorded in this file to a name the file defines more "
     "than once: for 1 the scan cannot tell which definition it reaches, and 1, written on an "
     "object, is matched by name only."),
    ("wm-shared-2-2", "NESTED.sharedNameNote(2, 2)",
     "No line is drawn for 4 calls the scan recorded in this file to a name the file defines more "
     "than once: for 2 the scan cannot tell which definition each one reaches, and 2, written on "
     "an object, are matched by name only."),
    ("wm-refused-0", "NESTED.refusedNote({})", "null"),
    ("wm-refused-1", "NESTED.refusedNote({same_name: 1})",
     "The scan could not match 1 function body in this file to exactly one definition, so the "
     "calls written in it add no dashed line and no stub line here."),
    ("wm-refused-2", "NESTED.refusedNote({same_name: 1, orphan: 1})",
     "The scan could not match 2 function bodies in this file to exactly one definition, so the "
     "calls written in them add no dashed line and no stub line here."),
    ("wm-hidden-fns-none", "NESTED.hiddenFunctionsNote(2, 2)", "null"),
    ("wm-hidden-fns-0-1", "NESTED.hiddenFunctionsNote(0, 1)",
     "This file's 1 function is not shown here for lack of room; the file's Library page lists "
     "it."),
    ("wm-hidden-fns-0-2", "NESTED.hiddenFunctionsNote(0, 2)",
     "This file's 2 functions are not shown here for lack of room; the file's Library page lists "
     "them all."),
    ("wm-hidden-fns-1-2", "NESTED.hiddenFunctionsNote(1, 2)",
     "The box is this file's first function by line; 1 more is not shown here for lack of room, "
     "and the file's Library page lists all 2."),
    ("wm-hidden-fns-2-4", "NESTED.hiddenFunctionsNote(2, 4)",
     "The boxes are this file's first 2 functions by line; 2 more are not shown here for lack of "
     "room, and the file's Library page lists all 4."),
    ("wm-hidden-stubs-none", "NESTED.hiddenStubsNote(2, 2)", "null"),
    ("wm-hidden-stubs-0-1", "NESTED.hiddenStubsNote(0, 1)",
     "The 1 file this file calls is not shown here for lack of room; the file's Library page "
     "lists it."),
    ("wm-hidden-stubs-0-2", "NESTED.hiddenStubsNote(0, 2)",
     "The 2 files this file calls are not shown here for lack of room; the file's Library page "
     "lists them all."),
    ("wm-hidden-stubs-1-2", "NESTED.hiddenStubsNote(1, 2)",
     "The stub shows 1 of the 2 files this file calls; 1 more is not shown here for lack of room, "
     "and the file's Library page lists them all."),
    ("wm-hidden-stubs-2-4", "NESTED.hiddenStubsNote(2, 4)",
     "The stubs show 2 of the 4 files this file calls; 2 more are not shown here for lack of "
     "room, and the file's Library page lists them all."),
)

PRELUDE = r"""
var RESULTS = {};
function bare(cls, fields) { return Object.assign(Object.create(cls.prototype), fields || {}); }
function texts(value) {
  const out = [];
  (function walk(item) {
    if (typeof item === "string") out.push(item);
    else if (Array.isArray(item)) item.forEach(walk);
    else if (item && typeof item === "object") Object.keys(item).forEach(key => walk(item[key]));
  })(value);
  return out;
}
var IV = bare(InsideView, {data: {nodes: [{id: "pkg/b.py", label: "b.py"}], kinds: {callable: ["function"]}},
                           _callable: new Set(["function"])});
var LIB = bare(LibraryView, {});
var CD = bare(ClassDiagram, {data: {nodes: []}, cardWidth: 300});
"""


# a small codebase whose real scan carries the class diagram's index notes and
# drawing counts, and the Inside view's port titles
SCANNED_FILES = {
    "pkg/__init__.py": "",
    "pkg/shapes.py": (
        "class Root:\n    pass\n\n\n"
        "class Shape(Root):\n    pass\n\n\n"
        "class Square(Shape):\n    pass\n\n\n"
        "class Holder:\n    def __init__(self):\n        self.shape = Square()\n\n\n"
        "class Lone:\n    pass\n\n\n"
        "class Alone:\n    pass\n"),
    "pkg/util.py": "def helper(value):\n    return value + 1\n",
    "pkg/app.py": ("from pkg.util import helper\n\n\n"
                   "def main():\n    return helper(1) + helper(2)\n"),
    "pkg/cli.py": ("from pkg.util import helper\n\n\n"
                   "def entry():\n    return helper(3)\n"),
    "web/lib.js": ("export class Panel {\n  open() { return 1; }\n}\n\n"
                   "export class WidePanel extends Panel {\n  widen() { return 2; }\n}\n"),
}

SCANNED_PRELUDE = r"""
function diagram(data) {
  const container = {innerHTML: "", querySelector: () => null, addEventListener: () => {}};
  return new ClassDiagram(container, data);
}
function without(names) {
  const copy = JSON.parse(JSON.stringify(PAYLOAD));
  copy.nodes.forEach(node => {
    if (node.objects) node.objects = node.objects.filter(row => names.indexOf(row.name) < 0);
  });
  return copy;
}
function notes(markup) {
  return (markup.match(/<div class="cd-note">[\s\S]*?<\/div>/g) || []).join("|");
}
function mores(name, patch) {
  const view = diagram(PAYLOAD);
  const focus = view._entries.find(entry => entry.row.name === name);
  const neighbourhood = Object.assign(view._neighbourhood(focus), patch);
  return view._layout(neighbourhood).mores.map(more => more.text).join("|");
}
function portTitles(fileId) {
  const index = PAYLOAD.nodes.findIndex(node => node.id === fileId);
  const markup = new InsideView(PAYLOAD).render(PAYLOAD.nodes[index], index, {});
  return (markup.match(/<title>[^<]*<\/title>/g) || []).join("|");
}
"""

# the index's closing note on a Python codebase where no shape was admitted as a record
NO_RECORDS = ('<div class="cd-note">No inferred records: no dictionary shape here is built and '
              'read widely enough for the scan to admit it as one.</div>')

SCANNED = (
    # ---- classdiagram.js: the index notes, over the classes the scan measured
    ("cd-index-notes-3", "notes(diagram(PAYLOAD)._indexPage())",
     '<div class="cd-note">3 have no recorded inheritance or holds with another scanned class '
     '— measured by the scan, not assumed.</div>|<div class="cd-note">2 TypeScript and '
     'JavaScript classes are not counted among them: their inheritance is not resolved '
     'yet.</div>|' + NO_RECORDS),
    ("cd-index-notes-1", "notes(diagram(without(['Alone', 'Lone', 'WidePanel']))._indexPage())",
     '<div class="cd-note">1 has no recorded inheritance or holds with another scanned class '
     '— measured by the scan, not assumed.</div>|<div class="cd-note">1 TypeScript and '
     'JavaScript class is not counted among them: its inheritance is not resolved yet.</div>|'
     + NO_RECORDS),
    ("cd-index-notes-0",
     "notes(diagram(without(['Alone', 'Lone', 'Holder', 'Panel', 'WidePanel']))._indexPage())",
     NO_RECORDS),
    # ---- classdiagram.js: the counts of the boxes a drawing leaves out
    ("cd-more-bases-1", "mores('Square', {hiddenAtLevel: [1, 0]})", "+1 more base"),
    ("cd-more-bases-2", "mores('Square', {hiddenAtLevel: [2, 0]})", "+2 more bases"),
    ("cd-more-level-1", "mores('Square', {hiddenAtLevel: [0, 1]})", "+1 more base at this level"),
    ("cd-more-level-2", "mores('Square', {hiddenAtLevel: [0, 2]})", "+2 more bases at this level"),
    ("cd-more-subs-1", "mores('Root', {hiddenSubs: 1})", "+1 more subclass"),
    ("cd-more-subs-2", "mores('Root', {hiddenSubs: 2})", "+2 more subclasses"),
    ("cd-more-above-1", "mores('Square', {hiddenAbove: 1})", "+1 more class further up the chain"),
    ("cd-more-above-2", "mores('Square', {hiddenAbove: 2})", "+2 more classes further up the chain"),
    ("cd-more-left-1", "mores('Square', {hiddenLeft: 1})", "+1 more class holds it"),
    ("cd-more-left-2", "mores('Square', {hiddenLeft: 2})", "+2 more classes hold it"),
    ("cd-more-right-1", "mores('Holder', {hiddenRight: 1})", "+1 more class it holds"),
    ("cd-more-right-2", "mores('Holder', {hiddenRight: 2})", "+2 more classes it holds"),
    # ---- insideview.js: a port's hover title, each line with its sites
    ("iv-port-titles", "portTitles('pkg/util.py')",
     "<title>pkg/app.py — helper ← main() · 2 sites</title>|"
     "<title>pkg/cli.py — helper ← entry() · 1 site</title>|<title>def helper(value)</title>"),
)


def _program(served, cases=None, prelude=""):
    """The node program: the served page, the nested functions, then every case.

    @param served: the served modules' source, concatenated in serving order (str)
    @param cases: the cases to run, CASES and PINS when omitted (tuple)
    @param prelude: script run after the shared prelude, before the cases (str)
    @return: the program, which prints every case's text as one JSON object (str)
    """
    lines = [served, PRELUDE, prelude, "var NESTED = {};"]
    for module, names in NESTED.items():
        own = (omniscient_next._DIR + "/" + module)
        with open(own, encoding="utf-8") as handle:
            source = handle.read()
        body = [module_constant(source, name) for name in CONSTANTS.get(module, ())]
        body += [nested_function(source, name) for name in names]
        body += ["NESTED.%s = %s;" % (name, name) for name in names]
        lines.append("(function () {\n  const esc = escMarkup;\n  const COLOUR = {call: \"C\"};\n"
                     "  const N = [{id: \"pkg/a.py\", label: \"a.py\"}, {id: \"pkg/b.py\", label: \"b.py\"},"
                     " {id: \"pkg/c.py\"}, {id: \"pkg/d.py\", label: \"d.py\"},"
                     " {id: \"pkg/e.py\", label: \"e.py\"}];\n"
                     + "\n".join(body) + "\n})();")
    for case_id, expression, _ in (CASES + PINS if cases is None else cases):
        lines.append("try { RESULTS[%s] = String(%s); } catch (error) { RESULTS[%s] = "
                     "\"THREW \" + error.message; }" % (json.dumps(case_id), expression,
                                                         json.dumps(case_id)))
    lines.append("console.log(JSON.stringify(RESULTS));")
    return "\n".join(lines)


def _served():
    """Every served module's source, concatenated in the order the producer serves them."""
    modules = jsexec.served_modules(omniscient_next._DIR)
    return jsexec.served_source(omniscient_next._DIR, modules[0], deps=modules)


def scanned_payload(root):
    """The payload build_data makes from a real scan of SCANNED_FILES.

    Steps: write the files under `root`, scan them through the real pipeline
    with the host's git listing switched off, so the walk fallback reads
    them, and build the page payload from the run's output.
    @param root: a fresh scratch folder (Path)
    @return: the page payload (dict)
    """
    from ambitgraph import inventory
    repo, out = root / "repo", root / "out"
    for relative_path, text in SCANNED_FILES.items():
        target = repo / relative_path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8", newline="\n")
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(inventory, "_git_files", lambda repo: None)
        advance(repo, ScanConfig(), out)
    return omniscient_next.build_data(str(out))


@pytest.fixture(scope="module")
def results():
    """Every case's text, built by one node run over the served page."""
    if not jsexec.NODE:
        pytest.skip("node not available")
    return jsexec.node_eval(_program(_served()), None)


@pytest.fixture(scope="module")
def scanned_results(tmp_path_factory):
    """Every scanned case's text, built by one node run over the payload of a real scan."""
    if not jsexec.NODE:
        pytest.skip("node not available")
    payload = scanned_payload(tmp_path_factory.mktemp("count_words"))
    return jsexec.node_eval(_program(_served(), SCANNED, SCANNED_PRELUDE), payload)


@pytest.mark.parametrize("case_id,expression,expected", CASES, ids=[case[0] for case in CASES])
def test_each_counted_text_reads_its_words_at_its_count(results, case_id, expression, expected):
    """The text a page script builds at this count reads exactly these words."""
    assert results[case_id] == expected, expression


@pytest.mark.parametrize("case_id,expression,expected", PINS, ids=[case[0] for case in PINS])
def test_a_text_that_reads_rightly_keeps_its_words_at_every_count(results, case_id, expression,
                                                                  expected):
    """A text that already chose its words by the count reads, at zero, one and two, as it always has."""
    assert results[case_id] == expected, expression


@pytest.mark.parametrize("case_id,expression,expected", SCANNED, ids=[case[0] for case in SCANNED])
def test_a_drawn_count_over_a_real_scan_keeps_its_words(scanned_results, case_id, expression,
                                                        expected):
    """A count the class diagram or the Inside view draws over a real scan reads as it always has."""
    assert scanned_results[case_id] == expected, expression


# a declaration whose parameters are a count and the two words to choose between
_WORD_PAIR_HELPER = re.compile(
    r"\bfunction\s+(?P<named>\w+)\s*\(\s*\w+\s*,\s*one\s*,\s*many\s*\)"
    r"|\bconst\s+(?P<arrow>\w+)\s*=\s*\(\s*\w+\s*,\s*one\s*,\s*many\s*\)\s*=>")


def _argument_count(source, view, opening):
    """How many arguments one call passes, or None when it spreads a list into them.

    Logic: walks the blanked view from the call's opening parenthesis to the
    one that closes it, counting the commas at the call's own depth; the
    original text between the two tells an empty call from a call of one
    string.
    @param source: the script as written (str)
    @param view: the same script with its strings and comments blanked (str)
    @param opening: the offset of the call's opening parenthesis (int)
    @return: the number of arguments, or None for a call that holds a spread (int or None)
    @raise AssertionError: when the parenthesis never closes
    """
    depth, commas = 0, 0
    for index in range(opening, len(view)):
        char = view[index]
        if char in "([{":
            depth += 1
        elif char in ")]}":
            depth -= 1
            if depth == 0:
                return (commas + 1) if source[opening + 1:index].strip() else 0
        elif depth == 1 and char == ",":
            commas += 1
        elif depth == 1 and view.startswith("...", index):
            return None
    raise AssertionError("a call at offset %d never closes" % opening)


def test_every_call_of_a_count_helper_hands_it_both_words():
    """A helper that chooses between two words by a count is always handed both words.

    A call that leaves the plural out prints the word "undefined" at every
    count but one. Each served script is read with its strings and comments
    blanked. A function declared with the parameters (count, one, many) is a
    count helper: one declared in the first served script is called from
    every script, and one declared in a later script from that script alone.
    Every call of a helper must pass three arguments, or spread a list that
    holds the two words.
    """
    modules = jsexec.served_modules(omniscient_next._DIR)
    scripts = {}
    for module in modules:
        with open(omniscient_next._DIR + "/" + module, encoding="utf-8") as handle:
            source = handle.read()
        scripts[module] = (source, symbols.blank_code(source, "c-style"))

    def declared(view):
        return {match.group("named") or match.group("arrow") for match in _WORD_PAIR_HELPER.finditer(view)}

    shared = declared(scripts[modules[0]][1])
    assert {"countNoun", "countWord"} <= shared, "the first served script declares the two shared count helpers"
    short = []
    for module, (source, view) in scripts.items():
        for name in sorted(shared | declared(view)):
            for call in re.finditer(r"(?<![\w.$])" + re.escape(name) + r"\s*\(", view):
                # the helper's own declaration is no call
                if view[:call.start()].rstrip().endswith("function"):
                    continue
                count = _argument_count(source, view, call.end() - 1)
                if count is not None and count < 3:
                    line = source.count("\n", 0, call.start()) + 1
                    short.append("%s line %d: %s is handed %d of its 3 arguments" % (module, line, name, count))
    assert not short, "\n".join(short)
