"""One escaper ships, and every view that escapes markup calls it.

WHY A STATIC POPULATION PIN EXISTS BESIDE THE RENDER PINS. "No second copy
anywhere" is a POPULATION claim, and a render pin cannot make it: the rail pins
draw the rail, so they would stay green while a second escaper lived on in a
view they never touch. This pin reads the shipped population instead.

⛔ WHY AN ALIAS IS SOUGHT IN ANY DECLARATOR POSITION. A pattern that requires
the declaration keyword immediately before the alias -- `const esc =
this._esc` -- misses every multi-declarator line: `const N=…, FC=…,
esc=this._esc;`, where no keyword precedes `esc`. Such an alias calls a method
that does not exist: a runtime TypeError in the graph view that holds it,
invisible to every rail pin. So the population is read from the SHIPPED MODULE
LIST and not from a glob, and the negative assertion carries positive
companions, because an absence pin that cannot tell "all gone" from "nothing
was ever there" proves neither.
"""
import pathlib
import re

import jsexec

NEXT = pathlib.Path(__file__).resolve().parent.parent / "ambitgraph" / "omniscient_next"

# the ONE escaper's name, and the module that must declare it
ESCAPER = "escMarkup"
ESCAPER_MODULE = "escape.js"

# the views that each draw escaped markup, and so must REFERENCE the shared
# escaper rather than merely not declare one of their own
#
# ⛔ charts.js IS ONE OF THEM, and no other pin covers it: its own escaper
# name is bound to the shared escaper, never to a local two-character one
# (`&` and `<`, blind to both quotes -- the shape this file exists to
# prevent). Its two NEGATIVE arms (no escaper body, no `_esc` method) are
# covered by the whole-tree arms below; this COMPANION is the only place its
# positive arm lives. Leaving it out would drop real coverage silently.
PREVIOUSLY_ESCAPED = ("charts.js", "graph.js", "library.js", "search.js",
                      "siderail.js")

# an escaper's SHAPE, not its name: a routine whose body turns an ampersand
# into its entity. Keyed to behaviour so a second escaper under a new name is
# still caught -- a filter that matches one spelling misses every other.
ESCAPER_SHAPE = re.compile(r"replace\s*\(\s*/&/")


def _served_modules():
    """The module list the page actually serves, read from the producer.

    Drawn from `_MODULES` in `__init__.py` rather than from a glob of the
    directory: a glob would include a file that ships to nobody and would miss
    that the ORDER matters, and this pin's subject is what is served.

    The parse itself lives in the node helper because the render pins need the
    same declaration to assemble their source. One reader means the two cannot
    disagree about what the page serves, which is the kind of disagreement that
    leaves a render pin exercising an arrangement this pin says is wrong.
    """
    return jsexec.served_modules(NEXT)


def test_the_served_module_list_begins_with_the_escaper():
    """Load order is this page's only import mechanism.

    The modules are concatenated into one script, so a module-scope function is
    in scope only for the modules that FOLLOW it. Served anywhere but first and
    the views before it draw unescaped values with no error to show for it.
    """
    served = _served_modules()
    assert served, "no modules parsed out of _MODULES"
    assert served[0] == ESCAPER_MODULE, (
        "%s must be served FIRST or the views ahead of it have no escaper in "
        "scope; the list begins %r" % (ESCAPER_MODULE, served[:3]))


def test_exactly_one_escaper_ships_in_the_whole_served_page():
    """The population claim: one implementation, found by shape not by name."""
    carriers = {}
    for name in _served_modules():
        hits = len(ESCAPER_SHAPE.findall(
            (NEXT / name).read_text(encoding="utf-8")))
        if hits:
            carriers[name] = hits
    assert carriers == {ESCAPER_MODULE: 1}, (
        "exactly one escaper-shaped body may ship, in %s. Found: %r -- a "
        "second one is a hand-copy whatever it is called, and the class this "
        "fix closes is three views each escaping differently."
        % (ESCAPER_MODULE, carriers))


def test_no_served_module_still_reaches_for_the_deleted_method():
    """No module reaches for `_esc`, through an alias in any declarator position.

    THE POSITIVE COMPANION IS THE SECOND ASSERTION: every view named in
    PREVIOUSLY_ESCAPED must REFERENCE the shared escaper. Without it this
    test would pass just as happily on a page that had deleted the escaping
    altogether, which is the failure it is least able to afford.
    """
    lingering = {}
    for name in _served_modules():
        body = (NEXT / name).read_text(encoding="utf-8")
        hits = [m for m in ("_esc(", "this._esc", "._esc") if m in body]
        if hits:
            lingering[name] = hits
    assert not lingering, (
        "a served module still reaches for the deleted `_esc`; a surviving "
        "alias calls a method that no longer exists and the view throws at "
        "draw time: %r" % (lingering,))

    missing = [name for name in PREVIOUSLY_ESCAPED
               if ESCAPER not in (NEXT / name).read_text(encoding="utf-8")]
    assert not missing, (
        "these views each carried their own escaper before the class fix and "
        "now reference no escaper at all, so the escaping was removed rather "
        "than shared: %r" % (missing,))
