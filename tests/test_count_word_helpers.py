"""The shared word choosers: one per language and package, each choosing a word's number from a count.

Every text that prints a number beside a noun chooses the noun's number, and
the verb's or pronoun's that agrees with it, through one of these:

  * the page scripts: escape.js's countNoun(number, one, many), which prints
    the number and the word, and countWord(number, one, many), which answers
    the word alone -- for a verb, a pronoun, or a label drawn apart from its
    number;
  * the ambitgraph package: explain.count_word(count, one, many);
  * the ambit_map package, which imports nothing from ambitgraph:
    registry.count_word(count, one, many) for a text built in code, and
    registry.inflect_counts for a template whose `noun(s)` marker is resolved
    against the number printed left of it.

All of them answer `one` for a count of exactly one and `many` for every other
count, zero included. The pins run each chooser at zero, one and two, so a
chooser that read zero as singular, or two as singular, fails here.

The page-script pins run the function as served, sliced out of escape.js and
run under node; they skip where node is absent, as the other page-script pins
do.
"""
import pathlib
import re

import pytest

import jsexec
from ambit_map import registry
from ambitgraph import explain

ROOT = pathlib.Path(__file__).resolve().parent.parent
NEXT = ROOT / "ambitgraph" / "omniscient_next"

needs_node = pytest.mark.skipif(jsexec.NODE is None, reason="node is not installed")

# each count the pins try, with the word every chooser must answer for it
COUNTS = ((0, "many"), (1, "one"), (2, "many"), (11, "many"))


def _run_escape_js(call):
    """Run one expression against escape.js's own functions under node.

    @param call: a JavaScript expression over the escape.js functions (str)
    @return: the expression's value, read back as JSON
    """
    source = jsexec.served_source(NEXT, "escape.js")
    script = source + "\nprocess.stdout.write(JSON.stringify(" + call + "));\n"
    return jsexec.node_eval(script, None)


@needs_node
def test_the_page_word_chooser_answers_the_word_alone_by_the_count():
    """countWord(n, "file", "files") answers "file" at one and "files" at zero, two and eleven, with no number."""
    got = _run_escape_js("[0, 1, 2, 11].map(n => countWord(n, 'file', 'files'))")
    assert got == ["files", "file", "files", "files"], got


@needs_node
def test_the_page_word_chooser_serves_a_verb_and_a_pronoun_too():
    """A verb and a pronoun agree through the same chooser: "1 file matches", "2 files match", "it" and "them"."""
    got = _run_escape_js(
        "[1, 2].map(n => countNoun(n, 'file', 'files') + ' ' + countWord(n, 'matches', 'match')"
        " + ', ' + countWord(n, 'it', 'them'))")
    assert got == ["1 file matches, it", "2 files match, them"], got


@needs_node
def test_the_page_count_noun_still_prints_the_number_and_the_word():
    """countNoun keeps its contract: the escaped number, a space and the word chosen by the count."""
    got = _run_escape_js(
        "[countNoun(0, 'family', 'families'), countNoun(1, 'family', 'families'),"
        " countNoun(2, 'family', 'families'), countNoun('<b>', 'x', 'xs')]")
    assert got == ["0 families", "1 family", "2 families", "&lt;b&gt; xs"], got


def test_the_page_word_chooser_is_declared_beside_count_noun_in_the_first_served_module():
    """countWord is a module-scope function of escape.js, the module served first, so every view has it in scope."""
    assert jsexec.served_modules(NEXT)[0] == "escape.js"
    source = (NEXT / "escape.js").read_text(encoding="utf-8")
    assert re.search(r"^function countWord\(number, one, many\) \{", source, re.M), (
        "escape.js declares no module-scope countWord(number, one, many)")


@pytest.mark.parametrize("count,which", COUNTS)
def test_the_ambitgraph_chooser_answers_by_the_count(count, which):
    """explain.count_word answers the singular word at one and the plural at every other count."""
    words = {"one": "unit", "many": "units"}
    assert explain.count_word(count, "unit", "units") == words[which]


@pytest.mark.parametrize("count,which", COUNTS)
def test_the_ambit_map_chooser_answers_by_the_count(count, which):
    """registry.count_word has the same contract as the ambitgraph chooser: one at one, many otherwise."""
    words = {"one": "minute", "many": "minutes"}
    assert registry.count_word(count, "minute", "minutes") == words[which]


def test_the_ambit_map_chooser_serves_a_verb():
    """A verb chosen by the same count agrees with its noun: "1 file points", "3 files point"."""
    said = ["%d %s %s" % (n, registry.count_word(n, "file", "files"),
                          registry.count_word(n, "points", "point")) for n in (1, 3)]
    assert said == ["1 file points", "3 files point"], said


def test_the_ambit_map_template_resolver_agrees_with_its_chooser():
    """A `(s)` template and the chooser give the same word at zero, one and two, so the two mechanisms never disagree."""
    for count in (0, 1, 2):
        assert (registry.inflect_counts("%d table(s)" % count)
                == "%d %s" % (count, registry.count_word(count, "table", "tables")))


def test_the_ambit_map_package_imports_nothing_from_ambitgraph():
    """ambit_map stays free of ambitgraph: its chooser is its own, not a reach into the other package."""
    importers = []
    for path in sorted((ROOT / "ambit_map").rglob("*.py")):
        text = path.read_text(encoding="utf-8")
        if re.search(r"^\s*(?:from\s+ambitgraph\b|import\s+ambitgraph\b)", text, re.M):
            importers.append(path.relative_to(ROOT).as_posix())
    assert not importers, importers
