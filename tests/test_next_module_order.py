"""The served module list is a DEPENDENCY DECLARATION, and this pin reads it as one.

WHY THIS EXISTS. The page's JavaScript modules are concatenated into one script
tag, so a module-scope name is in scope only for the modules that FOLLOW the one
declaring it. There is no import mechanism; `_MODULES` order IS the dependency
graph, written as a flat tuple with nothing stating what depends on what.

⛔ AND THE FAILURE IS A PAGE THAT DOES NOT LOAD, FOUND BY NOBODY. Served after
its consumer, a declaration becomes a name used before it exists: the script
throws at page load, the whole page is blank, and NO test that loads a single
module in isolation can see it -- each module parses, each unit pin passes, and
the thing nobody tested is the arrangement that ships.

THE charts.js -> library.js PAIR is asserted by name below, so its failure says
which two modules are out of order. But the general pin is the one that matters:
it DERIVES every declarer/consumer pair from the modules themselves, so a
dependency introduced later is ordered correctly or this reds -- where a pin
naming only the current pair would pass while the next one broke the page.
"""
import pathlib
import re

import pytest

NEXT = (pathlib.Path(__file__).resolve().parent.parent
        / "ambitgraph" / "omniscient_next")

# a module-scope declaration: `const NAME =`, `function NAME(`, `class NAME`,
# at column 0, which is how these modules declare the names they share
_DECL = re.compile(r"^(?:const|let|var|function|class)\s+([A-Z][A-Za-z0-9_$]*)",
                   re.M)


def _served():
    """The served list, read from the producer's declaration, not globbed."""
    source = (NEXT / "__init__.py").read_text(encoding="utf-8")
    match = re.search(r"_MODULES\s*=\s*\((.*?)\)", source, re.S)
    assert match, "_MODULES is no longer a parenthesised literal in __init__.py"
    names = re.findall(r'"([^"]+\.js)"', match.group(1))
    assert names, "no modules parsed out of _MODULES"
    return names


def _text(name):
    return (NEXT / name).read_text(encoding="utf-8")


def _shared_declarations(served):
    """Module-scope names declared in exactly ONE served module.

    Names declared in more than one are SKIPPED rather than guessed about: the
    pin cannot say which declaration a reference resolves to, and asserting an
    order on a guess would fail for a reason that is not the page's.
    """
    where = {}
    for name in served:
        for decl in set(_DECL.findall(_text(name))):
            where.setdefault(decl, []).append(name)
    return {decl: mods[0] for decl, mods in where.items() if len(mods) == 1}


def test_the_pair_this_round_added_is_ordered(request):
    """charts.js declares what library.js calls, so it must be served first.

    Asserted by NAME as well as by derivation, because a named assertion
    states this one ordering in words a reader finds without running the
    derivation.
    """
    served = _served()
    if "charts.js" not in served:
        pytest.skip("this tree does not serve charts.js")
    assert "library.js" in served, "library.js is not served at all"
    assert served.index("charts.js") < served.index("library.js"), (
        "charts.js declares CodeCharts and library.js calls it. Served after "
        "library.js, that name is used before it exists and the page throws at "
        "load with nothing rendered. Order: %r" % (served,))


def test_objectcard_is_served_after_graph_and_before_library(request):
    """objectcard.js draws the made-of line and the Structure card, and it
    measures a card's text with graph.js's textW/fit while library.js calls
    its summary()/render() to draw them -- so it must load after graph.js
    (whose textW/fit it calls) and before library.js (which calls it). An
    unserved objectcard.js fails this pin rather than skipping it.
    """
    served = _served()
    assert "objectcard.js" in served, (
        "objectcard.js is not served at all: %r" % (served,))
    assert "graph.js" in served, "graph.js is not served at all"
    assert "library.js" in served, "library.js is not served at all"
    assert served.index("graph.js") < served.index("objectcard.js"), (
        "objectcard.js calls graph.js's textW/fit, so graph.js must be served "
        "first. Order: %r" % (served,))
    assert served.index("objectcard.js") < served.index("library.js"), (
        "objectcard.js declares ObjectCard, which library.js calls. Served "
        "after library.js, that name is used before it exists and the page "
        "throws at load with nothing rendered. Order: %r" % (served,))


def test_insideview_is_served_after_objectcard_and_graph_and_before_library(request):
    """insideview.js reads graph.js's textW/fit (the same width model
    objectcard.js shares) and draws every card through ObjectCard's own
    render()/rowFor()/summary(), so it must load after both; library.js
    constructs InsideView and calls its render(), so insideview.js must
    load before library.js. An unserved insideview.js fails this pin by
    name rather than skipping it.
    """
    served = _served()
    assert "insideview.js" in served, (
        "insideview.js is not served at all: %r" % (served,))
    assert "graph.js" in served, "graph.js is not served at all"
    assert "objectcard.js" in served, "objectcard.js is not served at all"
    assert "library.js" in served, "library.js is not served at all"
    assert served.index("graph.js") < served.index("insideview.js"), (
        "insideview.js calls graph.js's textW/fit, so graph.js must be "
        "served first. Order: %r" % (served,))
    assert served.index("objectcard.js") < served.index("insideview.js"), (
        "insideview.js draws every card through ObjectCard, so "
        "objectcard.js must be served first. Order: %r" % (served,))
    assert served.index("insideview.js") < served.index("library.js"), (
        "insideview.js declares InsideView, which library.js constructs "
        "and calls. Served after library.js, that name is used before it "
        "exists and the page throws at load with nothing rendered. "
        "Order: %r" % (served,))


def test_wholemap_is_served_after_insideview(request):
    """wholemap.js builds each file's function floor from InsideView's floor
    model, constructing InsideView the first time the floor opens, so
    insideview.js must load before it: a class binding stays in its dead
    zone until its module runs, and a typeof test does not guard that. An
    unserved wholemap.js fails this pin by name rather than skipping it.
    """
    served = _served()
    assert "wholemap.js" in served, (
        "wholemap.js is not served at all: %r" % (served,))
    assert "insideview.js" in served, "insideview.js is not served at all"
    assert served.index("insideview.js") < served.index("wholemap.js"), (
        "wholemap.js constructs InsideView for the function floor, so "
        "insideview.js must be served first; served after it, the name is "
        "still in its dead zone whenever the floor opens before that module "
        "has run. Order: %r" % (served,))


def test_classdiagram_is_served_after_escape_graph_and_objectcard(request):
    """classdiagram.js reads escape.js's escMarkup, graph.js's textW/fit and
    objectcard.js's ObjectCard.measure/draw to lay out and draw every box,
    so all three must be served before it; it constructs no InsideView and
    needs no LibraryView. An unserved classdiagram.js fails this pin by
    name rather than skipping it.
    """
    served = _served()
    for dep in ("escape.js", "graph.js", "objectcard.js"):
        assert dep in served, "%s is not served at all" % dep  # premise
    assert "classdiagram.js" in served, (
        "classdiagram.js is not served at all: %r" % (served,))
    for dep in ("escape.js", "graph.js", "objectcard.js"):
        assert served.index(dep) < served.index("classdiagram.js"), (
            "classdiagram.js reads %s's own exports to lay out and draw "
            "every box, so %s must be served first. Order: %r"
            % (dep, dep, served))


def test_every_derived_dependency_is_ordered(request):
    """THE GENERAL PIN. Every shared module-scope name is declared before use.

    This is the arm that outlives the pair above: it reads the modules rather
    than a list kept beside the test, so a dependency added later is covered
    without this file being edited.
    """
    served = _served()
    declared_in = _shared_declarations(served)
    assert declared_in, (
        "no shared module-scope declarations were found at all -- the pattern "
        "no longer matches how these modules declare names, so this pin is "
        "vacuous and must be fixed rather than trusted")

    position = {name: i for i, name in enumerate(served)}
    wrong = []
    for decl, home in sorted(declared_in.items()):
        word = re.compile(r"\b%s\b" % re.escape(decl))
        for consumer in served:
            if consumer == home:
                continue
            if word.search(_text(consumer)):
                if position[home] > position[consumer]:
                    wrong.append((decl, home, consumer))
    assert not wrong, (
        "these names are USED by a module served BEFORE the module that "
        "declares them, so the page throws at load and no single-module test "
        "can see it: %s\nServed order: %r"
        % ("; ".join("%s declared in %s, used by %s" % w for w in wrong),
           served))


def test_the_derivation_actually_found_the_pair_it_should(request):
    """⛔ THE CONTROL, because the general pin above passes VACUOUSLY if the
    derivation finds nothing.

    An empty or near-empty `declared_in` would satisfy the ordering assertion
    while proving nothing about the page. This asserts the derivation found
    one dependency known to exist, CodeCharts from charts.js used by
    library.js — so a pattern that stops matching reds here instead of
    quietly passing there.
    """
    served = _served()
    if "charts.js" not in served:
        pytest.skip("this tree does not serve charts.js")
    declared_in = _shared_declarations(served)
    assert declared_in.get("CodeCharts") == "charts.js", (
        "the derivation did not find CodeCharts declared in charts.js, so the "
        "general ordering pin is not covering the pair this round added. "
        "Found: %r" % (sorted(declared_in.items())[:12],))
    assert re.search(r"\bCodeCharts\b", _text("library.js")), (
        "library.js no longer references CodeCharts, so the pair this pin was "
        "written for is gone -- check whether the drawing feature still ships "
        "before relaxing anything here")
