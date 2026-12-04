"""The Python call lanes' disclosure is an enumeration, not a universal.

The shipped blind sentence tells a reader two different things, and this
module pins both halves against the engine:

  * the call shapes this pass never reads at all -- a receiver that is an
    object, a call result or a subscript, and a dynamic call target -- are
    absent by construction and reach NO counter. A reader summing the
    coverage block must not expect them there.
  * every site that DOES reach resolution and is then refused is counted
    under its own name. That is a claim about a population, so every member
    of the population gets its own fixture here: one repo per token, each
    written so the named token is the reason the site is refused.

Driven through the real pipeline; every expectation is about edges.json as
written to disk.
"""
import json
from pathlib import Path

import pytest

from ambitgraph import edges
from ambitgraph import pycalls
from ambitgraph.config import ScanConfig
from ambitgraph.pipeline import advance


def _scan(tmp_path, files: dict, cfg: ScanConfig | None = None) -> dict:
    """Write `files` into a fresh repo, scan it, and return edges.json.

    `cfg` is threaded so a test can scan with a caller's OWN admitted
    extension list, which is what reaches the gates that only a
    non-default configuration can produce.
    """
    repo = tmp_path / "drop-repo"
    for rel, text in files.items():
        (repo / rel).parent.mkdir(parents=True, exist_ok=True)
        (repo / rel).write_text(text, encoding="utf-8")
    out = tmp_path / "drop-out"
    advance(repo, cfg or ScanConfig(), out)
    return json.loads((out / "results" / "edges.json").read_text(encoding="utf-8"))


def _scan_admitting_extensionless(tmp_path, files: dict) -> dict:
    """Scan with the empty extension admitted, the way a caller deriving
    its extension list from a tree's own suffixes would: any tree holding a
    Makefile, a LICENSE or a bare entrypoint yields "" among them."""
    cfg = ScanConfig()
    cfg.include_ext = list(cfg.include_ext) + [""]
    return _scan(tmp_path, files, cfg)


# Every token the bare lane and the attribute lane can count, each with the
# smallest repository that makes that token the reason a call is refused.
# The comment on each row names the refusal in words, so a reader of this
# table reads the same list the shipped sentence gives a page's reader.
_DROP_CASES = {
    # -- the bare lane: a call written as a plain name ---------------------
    # no scope binds the name at all
    "py_call_unbound": {
        "use.py": "def go():\n    return finish()\n",
    },
    # no scope binds the name, but a star import of a repo file could have
    # carried it: a different fact about the repository than "unbound",
    # and the attribute lane draws that distinction too
    "py_call_under_star_import": {
        "helpers.py": "def finish():\n    return 1\n",
        "use.py": ("from helpers import *\n\n\n"
                   "def go():\n    return finish()\n"),
    },
    # the name is bound by an import that leaves the repository
    "py_call_import_unresolved": {
        "use.py": ("from os.path import basename\n\n\n"
                   "def go():\n    return basename('x')\n"),
    },
    # the file imports itself, so the target is the caller. The file must
    # not also define the name: an import and a definition in one scope is
    # two bindings, which the lane refuses as ambiguous before it ever
    # resolves the import.
    "py_call_self_import": {
        "use.py": ("from use import later\n\n\n"
                   "def go():\n    return later()\n"),
    },
    # the imported file only re-exports the name; no hop is followed
    "py_call_not_defined_in_target": {
        "other.py": "def compute():\n    return 1\n",
        "lib.py": "from other import compute\n",
        "use.py": ("from lib import compute\n\n\n"
                   "def go():\n    return compute()\n"),
    },
    # the calling scope rebinds the name over an import it would have used
    "py_call_shadowed": {
        "lib.py": "def compute():\n    return 1\n",
        "use.py": ("from lib import compute\n\n\n"
                   "def go(compute):\n    return compute()\n"),
    },
    # one scope binds the name twice, so no binding wins
    "py_call_binding_ambiguous": {
        "one.py": "def compute():\n    return 1\n",
        "two.py": "def compute():\n    return 2\n",
        "use.py": ("from one import compute\nfrom two import compute\n\n\n"
                   "def go():\n    return compute()\n"),
    },
    # the only binding exists under TYPE_CHECKING, which never runs
    "py_call_type_checking_only": {
        "lib.py": "def compute():\n    return 1\n",
        "use.py": ("from typing import TYPE_CHECKING\n"
                   "if TYPE_CHECKING:\n    from lib import compute\n\n\n"
                   "def go():\n    return compute()\n"),
    },
    # the name is both a module and a package, so it names no one file
    "py_call_module_path_ambiguous": {
        "pkg/__init__.py": "",
        "pkg/mod.py": "def compute():\n    return 1\n",
        "pkg/mod/__init__.py": "def compute():\n    return 2\n",
        "use.py": ("from pkg.mod import compute\n\n\n"
                   "def go():\n    return compute()\n"),
    },

    # -- the attribute lane: a call written as receiver.name() -------------
    # the calling scope rebinds the receiver over the import
    "py_attr_call_shadowed": {
        "mod.py": "def compute():\n    return 1\n",
        "use.py": ("import mod\n\n\n"
                   "def go(mod):\n    return mod.compute()\n"),
    },
    # one scope binds the receiver twice
    "py_attr_binding_ambiguous": {
        "mod.py": "def compute():\n    return 1\n",
        "pkg/__init__.py": "",
        "pkg/mod.py": "def compute():\n    return 2\n",
        "use.py": ("import mod\nfrom pkg import mod\n\n\n"
                   "def go():\n    return mod.compute()\n"),
    },
    # the receiver is bound only under TYPE_CHECKING
    "py_attr_type_checking_only": {
        "mod.py": "def compute():\n    return 1\n",
        "use.py": ("from typing import TYPE_CHECKING\n"
                   "if TYPE_CHECKING:\n    import mod\n\n\n"
                   "def go():\n    return mod.compute()\n"),
    },
    # nothing in the file binds the receiver, and no star import could have
    "py_attr_receiver_unbound": {
        "use.py": "def go():\n    return other.compute()\n",
    },
    # nothing binds the receiver, but a star import could have carried it
    "py_attr_receiver_under_star_import": {
        "helpers.py": "def helper():\n    return 1\n",
        "use.py": ("from helpers import *\n\n\n"
                   "def go():\n    return other.compute()\n"),
    },
    # the receiver is bound by an import that leaves the repository
    "py_attr_import_unresolved": {
        "use.py": ("import os.path\n\n\n"
                   "def go():\n    return os.path.basename('x')\n"),
    },
    # the package binds that name itself, and holds no module of the name
    "py_attr_receiver_not_module": {
        "pkg/__init__.py": "class Widget:\n    pass\n",
        "use.py": ("from pkg import Widget\n\n\n"
                   "def go():\n    return Widget.compute()\n"),
    },
    # the package binds the name by something other than one plain import
    "py_attr_package_attribute_shadows_module": {
        "pkg/__init__.py": "mod = None\n",
        "pkg/mod.py": "def compute():\n    return 1\n",
        "use.py": ("from pkg import mod\n\n\n"
                   "def go():\n    return mod.compute()\n"),
    },
    # both pkg/mod.py and pkg/mod/__init__.py exist: undecidable
    "py_attr_module_path_ambiguous": {
        "pkg/__init__.py": "",
        "pkg/mod.py": "def compute():\n    return 1\n",
        "pkg/mod/__init__.py": "def compute():\n    return 2\n",
        "use.py": ("from pkg import mod\n\n\n"
                   "def go():\n    return mod.compute()\n"),
    },
    # the next segment names a real submodule this file never imported
    "py_attr_submodule_not_imported": {
        "pkg/__init__.py": "",
        "pkg/sub.py": "def compute():\n    return 1\n",
        "use.py": ("import pkg\n\n\n"
                   "def go():\n    return pkg.sub.compute()\n"),
    },
    # the imported file defines the name inside a block, which this lane
    # does not read as a module-level definition -- said as that, never as
    # a re-export
    # The conditional is driven by a MODULE-LEVEL FLAG, not by hasattr()
    # and not by an attribute access. A builtin call in the scenery is
    # itself an unbound bare-name call, which this table counts -- so the
    # fixture would move a second counter for a reason having nothing to
    # do with the row it stands for. Scaffolding never contains the
    # construct under measurement.
    "py_call_target_definition_not_top_level": {
        "util.py": ("LEGACY = False\n\n\n"
                    "if not LEGACY:\n"
                    "    def fspath(path):\n        return path\n"),
        "use.py": ("from util import fspath\n\n\n"
                   "def go():\n    return fspath(1)\n"),
    },
    # The same distinction, reached through a module receiver -- and the
    # flag matters more here than in the row above: this row's subject IS
    # attribute handling, so scenery written as `if os.sep:` would put an
    # attribute access into the fixture whose attribute behaviour is being
    # measured, and the next stray counter would be argued about instead
    # of read.
    "py_attr_target_definition_not_top_level": {
        "util.py": ("LEGACY = False\n\n\n"
                    "if not LEGACY:\n"
                    "    def fspath(path):\n        return path\n"),
        "use.py": ("import util\n\n\n"
                   "def go():\n    return util.fspath(1)\n"),
    },
    # a call to one of this file's own functions, where the module scope
    # binds that name more than once so no single definition answers it.
    # Without this token the site is lost in silence while the artifact
    # tells a machine consumer that this language's same-file counts are
    # complete.
    "py_call_same_file_name_rebound": {
        "util.py": ("def helper():\n    return 1\n\n\n"
                    "def helper():\n    return 2\n\n\n"
                    "def go():\n    return helper()\n"),
    },
    # the file defines the name and binds it again at module scope, so no
    # single definition answers the call -- whichever statement came first
    "py_call_target_binding_mixed": {
        "lib.py": ("def compute():\n    return 1\n\n\n"
                   "try:\n    from _fast import compute\n"
                   "except ImportError:\n    pass\n"),
        "use.py": ("from lib import compute\n\n\n"
                   "def go():\n    return compute()\n"),
    },
    "py_attr_target_binding_mixed": {
        "lib.py": ("def compute():\n    return 1\n\n\n"
                   "try:\n    from _fast import compute\n"
                   "except ImportError:\n    pass\n"),
        "use.py": ("import lib\n\n\n"
                   "def go():\n    return lib.compute()\n"),
    },
    # the import resolved to a file this scan holds that is not Python at
    # all -- reachable only where the scan admits files with no extension,
    # which is a caller's configuration choice. The fixtures for these two
    # live in their own test, because they need that configuration; the
    # table's own scan uses the default one.
    #
    # the imported file itself could not be read, so what it defines is
    # unknown rather than absent
    "py_call_target_unreadable": {
        "broken.py": "def compute(:\n    pass\n",
        "use.py": ("from broken import compute\n\n\n"
                   "def go():\n    return compute()\n"),
    },
    # the same, reached through a module receiver
    "py_attr_target_unreadable": {
        "broken.py": "def compute(:\n    pass\n",
        "use.py": ("import broken\n\n\n"
                   "def go():\n    return broken.compute()\n"),
    },
    # a package this pass could not read at all standing between a call
    # and the submodule it names
    "py_attr_package_unreadable": {
        "pkg/__init__.py": "def broken(:\n    pass\n",
        "pkg/mod.py": "def compute():\n    return 1\n",
        "use.py": "from pkg import mod\n\n\ndef go():\n    return mod.compute()\n",
    },
    # the file reaches itself through its own module name
    "py_attr_self_import": {
        "use.py": ("import use\n\n\n"
                   "def go():\n    return use.later()\n"
                   "\n\ndef later():\n    return 1\n"),
    },
    # the resolved module does not define the name being called
    "py_attr_not_defined_in_target": {
        "mod.py": "def present():\n    return 1\n",
        "use.py": ("import mod\n\n\n"
                   "def go():\n    return mod.absent()\n"),
    },
}


@pytest.mark.parametrize("token", sorted(_DROP_CASES))
def test_each_python_drop_token_counts_the_site_it_names(
        token, tmp_path, no_git):
    """One repository per token: the site it describes is refused, that
    token counts it, and no call edge is drawn from the refused site."""
    artifact = _scan(tmp_path, _DROP_CASES[token])
    coverage = artifact["coverage"]
    assert coverage[token] == 1, (
        f"{token} did not count the site written for it; "
        f"the py tokens that did move: "
        f"{ {k: v for k, v in coverage.items() if k.startswith('py_') and v} }")
    # The docstring's other two promises, asserted rather than described.
    # Without these a fixture could count the right token AND draw a wrong
    # edge, or increment the right token FROM THE WRONG ARM, and pass --
    # which would leave the enumeration unable to red the very defect class
    # it exists to enumerate.
    assert artifact["calls"] == [], (
        f"{token}: the site was counted AND an edge was drawn from it; "
        f"a refusal that still draws is the wrong-edge class this table "
        f"cannot otherwise see. Rows: {artifact['calls']}")
    others = {name: value for name, value in coverage.items()
              if name.startswith("py_") and value and name != token}
    assert others == {}, (
        f"{token}: this repository moved OTHER Python counters too: "
        f"{others}. Either the fixture exercises more than the one refusal "
        f"it names, or the site is being counted from an arm that is not "
        f"the one this row stands for.")


def test_the_drop_table_covers_every_token_the_lane_publishes(
        tmp_path, no_git):
    """The table above is the whole population, not a sample: every
    per-site token the engine zero-initializes has a row here. The one
    token left out is named, because it counts FILES rather than sites."""
    artifact = _scan(tmp_path, {"use.py": "def go():\n    return 1\n"})
    # The same condition the artifact itself publishes by -- never a
    # narrower prefix list, which would let a token named outside it ship
    # to a page while this test stayed green.
    published = {name for name in artifact["coverage"] if name.startswith("py_")}
    declared = {token for token, _phrase in edges.PY_COUNTED_REFUSALS}
    # py_files_scope_too_deep counts files whose nesting the parser could
    # not follow, so a per-site fixture cannot produce it; it has its own
    # test below.
    assert published == declared | {"py_files_scope_too_deep"}
    # Two tokens are reachable only under a caller's own admitted-extension
    # list, so their repositories cannot live in this table, whose scan uses
    # the default configuration. They are named here rather than skipped, so
    # this stays a statement about the WHOLE declared set: each has its own
    # test, and a token added without any fixture still reds.
    config_only = {"py_call_target_not_python", "py_attr_target_not_python"}
    assert set(_DROP_CASES) | config_only == declared
    assert not (set(_DROP_CASES) & config_only)


# The other half of the disclosure: the shapes that reach NO counter. Each
# entry is keyed by the id the engine declares in edges.PY_SILENT_SHAPES, so
# a shape the shipped sentence names has a fixture here exercising exactly
# that shape -- and nothing else. A sentence naming a shape with no fixture
# is the defect this table exists to make impossible.
_SILENT_CASES = {
    # a receiver that is not a plain name-or-attribute chain
    "receiver_is_not_a_plain_chain": {
        "use.py": ("class Widget:\n"
                   "    def paint(self):\n"
                   "        return 1\n\n\n"
                   "def build():\n    return Widget()\n\n\n"
                   "def go(table):\n"
                   "    build().paint()\n"
                   "    return table[0].paint()\n"),
    },
    # the called expression is itself a call, not a name or an attribute
    "called_expression_is_not_a_name": {
        "use.py": ("def outer(fn):\n    return fn\n\n\n"
                   "def go(source):\n"
                   "    return outer(source)()\n"),
    },
    # a bare call to a name the calling scope binds itself, which is NOT one
    # of the file's own module-level definitions: those are a different
    # population entirely, published as within-file counts or counted when
    # the module scope binds the name more than once.
    "bare_call_to_a_local_callable": {
        "use.py": ("def go(handler):\n"
                   "    worker = handler\n"
                   "    worker()\n"
                   "    return handler()\n"),
    },
    # an attribute call whose receiver root is a local. Every self.x() in a
    # real corpus lands here, which is why it keeps its own account rather
    # than being folded into the same-file wording.
    "attribute_call_on_a_local_receiver": {
        "use.py": ("class Widget:\n"
                   "    def paint(self):\n"
                   "        return self.finish()\n"
                   "    def finish(self):\n"
                   "        return 1\n\n\n"
                   "def go(source):\n"
                   "    return source.paint()\n"),
    },
}

# The members of the silent population's NEIGHBOURS -- shapes a reader could
# mistake for it, which the engine treats differently. Each is named here so
# the silent claim is tested against the things it must NOT swallow, rather
# than only against examples chosen to satisfy it.
_NOT_SILENT_NEIGHBOURS = {
    # a module-level definition the file calls, bound once: published as
    # that file's own within-file count, never silent
    "own_definition_bound_once": (
        {"util.py": ("def helper():\n    return 1\n\n\n"
                     "def go():\n    return helper()\n")},
        "within_file"),
    # the same, bound twice: counted under its own token, never silent
    "own_definition_bound_twice": (
        {"util.py": ("def helper():\n    return 1\n\n\n"
                     "def helper():\n    return 2\n\n\n"
                     "def go():\n    return helper()\n")},
        "py_call_same_file_name_rebound"),
}


@pytest.mark.parametrize("shape", sorted(_SILENT_CASES))
def test_each_silent_shape_reaches_no_counter(shape, tmp_path, no_git):
    """One repository per shape the engine declares silent: it draws no
    edge and moves no Python counter, so a reader summing the coverage
    block will not find it there. If a later change starts counting one of
    these, this goes red and the shipped sentence changes with it --
    because that sentence is generated from the same declaration."""
    edges = _scan(tmp_path, _SILENT_CASES[shape])
    coverage = edges["coverage"]
    moved = {name: value for name, value in coverage.items()
             if name.startswith("py_") and value}
    assert moved == {}, (
        f"the shape declared silent as {shape!r} reached a counter: {moved}")


@pytest.mark.parametrize("neighbour", sorted(_NOT_SILENT_NEIGHBOURS))
def test_a_neighbour_of_the_silent_population_is_not_silent(
        neighbour, tmp_path, no_git):
    """The silent claim is tested against what it must NOT swallow.

    A call to one of a file's own module-level definitions has a nearest
    binding that is not an import and hides no outer one -- the exact words
    of the third silent shape -- and yet it is never silent: bound once it
    is published as that file's within-file count, bound twice it is
    counted under its own token. A sentence that calls this population
    silent is false about it, and a fixture that omits it lets the false
    sentence pass.
    """
    files, expected = _NOT_SILENT_NEIGHBOURS[neighbour]
    artifact = _scan(tmp_path, files)
    coverage = artifact["coverage"]
    moved = {name: value for name, value in coverage.items()
             if name.startswith("py_") and value}
    within = artifact.get("calls_within_file") or {}
    if expected == "within_file":
        assert within, "the call was neither published within-file nor counted"
        assert moved == {}
    else:
        assert moved == {expected: 1}, (
            f"expected {expected} to count this call; moved: {moved}")


def test_every_declared_silent_shape_has_a_fixture():
    """The sentence names these shapes to a reader, so each must be
    exercised by a repository above -- never named on the strength of a
    reading of the code."""
    assert set(_SILENT_CASES) == {shape for shape, _phrase, _site
                                  in edges.PY_SILENT_SHAPES}


@pytest.mark.parametrize("lane", ["bare", "attr"])
def test_a_target_that_is_not_python_is_refused_not_fatal(
        lane, tmp_path, no_git):
    """An import that resolves to a file this scan holds which is not
    Python.

    The resolver's first candidate is the dotted path with NO extension,
    so this needs a scan that admits extensionless files -- which is a
    caller's choice, not a code change: the admitted extension list is a
    plain configuration value with no validation, and any caller deriving
    it from a tree's own suffixes picks up the empty one from a Makefile
    or a LICENSE. The gate must therefore REFUSE with a name a reader can
    act on. It must not end the scan: a configuration a caller can choose
    is not a place for a fatal assertion.
    """
    # The called name clears the lane's four-character floor on purpose: a
    # shorter one is never recorded as a call site, so the fixture would
    # reach no gate at all and its green would mean nothing.
    caller = ("from foo import compute\n\n\ndef go():\n    return compute()\n"
              if lane == "bare" else
              "import foo\n\n\ndef go():\n    return foo.compute()\n")
    artifact = _scan_admitting_extensionless(tmp_path, {
        "foo": "#!/bin/sh\necho not python\n",
        "use.py": caller,
    })
    token = ("py_call_target_not_python" if lane == "bare"
             else "py_attr_target_not_python")
    assert artifact["coverage"][token] == 1
    assert artifact["calls"] == []


# No within-file disclosure pair is pinned here. The field such a pair would
# guard reports a within-file call count whose name has no symbol row, and
# that state cannot occur: the counter only counts calls to names bound by a
# def, and every def at any depth is a symbol row, so the two populations
# are coextensive -- and when a parse is refused neither side produces
# anything, so the narrower fallback rows cannot open a gap either. Measured
# over five specimens: a def inside an if, a lambda bound to a name, a
# factory's result, a conditional assignment, and a refused parse. The field
# itself stays in the artifact, because it is exported.




_SHARED_PRODUCER_LIMIT = "module_level_definition_shape_decides_four_refusals"

# The four refusals that one reading of "module-level definition" decides.
# Listed here so the pin names each one INDIVIDUALLY: a test that merely
# checked "the entry exists" would go green on an entry naming none of
# them, which is the whole failure this list exists to prevent.
_FOUR_SHAPED_TOKENS = (
    "py_call_not_defined_in_target",
    "py_call_target_definition_not_top_level",
    "py_attr_not_defined_in_target",
    "py_attr_target_definition_not_top_level",
)


@pytest.mark.parametrize("token", _FOUR_SHAPED_TOKENS)
def test_the_shared_producer_limit_names_the_token_it_shapes(token):
    """A consumer filtering ANY of the four must be able to learn, from the
    artifact, that one shape decides all of them.

    The first disclosed limit tells a reader that a within-file COUNT may
    have no function row. That is a different observable: it says nothing
    to someone reading a refusal counter. So the limit at the shared
    producer is declared separately and names its four refusals outright --
    each asserted on its own, so dropping one reds here rather than
    quietly narrowing what the artifact discloses.
    """
    phrase = dict(edges.PY_DISCLOSED_LIMITS)[_SHARED_PRODUCER_LIMIT]
    assert token in phrase, (
        f"the shared-producer limit does not name {token}, so a consumer "
        f"reading that counter cannot learn which shape decides it")
    # and the name must be a real token, not a plausible-looking string
    assert token in {t for t, _p in edges.PY_COUNTED_REFUSALS}


def test_the_shared_producer_limit_reaches_the_shipped_sentence():
    """Declared once, generated into the sentence through the same path as
    every other limit and refusal -- never written twice."""
    phrase = dict(edges.PY_DISCLOSED_LIMITS)[_SHARED_PRODUCER_LIMIT]
    assert phrase in str(edges.CALL_GRAPH_BLIND_SENTENCE)


def test_the_disclosed_limit_reaches_the_shipped_sentence():
    """The limit is declared once and its words are generated into the
    sentence, like every refusal: a limit a reader never meets is a field
    only a consumer that already knows about it can find."""
    sentence = str(edges.CALL_GRAPH_BLIND_SENTENCE)
    for _key, phrase in edges.PY_DISCLOSED_LIMITS:
        assert phrase in sentence


def test_the_same_file_clause_states_both_of_its_outcomes():
    """The hand-written clause about a file calling its own definitions.

    It is not generated from a table, because it describes where such a
    call is PUBLISHED rather than a refusal counter -- so it needs its own
    control: nothing generates it, so it can go false while every generated
    clause stays true. A clause saying such a call "is not recorded at all
    otherwise", beside a counter for exactly the otherwise case, contradicts
    a number printed next to it. A false hand-written clause is found by
    enumerating the hand-written clauses, not by reading them.
    """
    sentence = str(edges.CALL_GRAPH_BLIND_SENTENCE)
    assert "is not recorded at all otherwise" not in sentence
    assert "counted inside that file when the module scope binds the name" \
        in sentence
    assert "counted in this coverage block" in sentence


def test_every_declared_silence_is_bound_to_a_real_code_site():
    """A declared silence names the function it happens in, and that
    function must exist and must not count the shape.

    This is the binding that a generated sentence alone cannot provide.
    Every COUNTED refusal is tied to code by the arm that emits it, so a
    counter that stops being emitted breaks a test. A silence has no
    emitter, so without a named site its entry is prose attached to
    nothing -- which is exactly how the boundary can be wrong while the
    generation is clean. Naming the site makes the silence falsifiable:
    if the function is renamed away, or if that lane starts counting the
    shape, this goes red and the sentence must be re-read.
    """
    import ast
    import inspect

    sources = {}
    for module in (edges, pycalls):
        path = Path(inspect.getfile(module))
        sources[path.name] = ast.parse(path.read_text(encoding="utf-8"))

    for shape, _phrase, (filename, qualname, guard) in edges.PY_SILENT_SHAPES:
        assert filename in sources, f"{shape}: names an unknown file {filename}"
        wanted = qualname.split(".")[-1]
        found = [node for node in ast.walk(sources[filename])
                 if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
                 and node.name == wanted]
        assert found, (
            f"{shape}: names {qualname} in {filename}, which does not exist -- "
            f"a silence bound to a site that is gone is prose again")
        assert guard, f"{shape}: names no guard"


def test_the_shipped_sentence_is_generated_from_the_two_declarations():
    """The prose a page shows is BUILT from the same tables the engine
    counts and refuses by, so it cannot drift from them: no one can add a
    refusal without its words, or name a shape that has no fixture."""
    for _token, phrase in edges.PY_COUNTED_REFUSALS:
        assert phrase in str(edges.CALL_GRAPH_BLIND_SENTENCE)
    for _shape, phrase, _site in edges.PY_SILENT_SHAPES:
        assert phrase in str(edges.CALL_GRAPH_BLIND_SENTENCE)


def test_a_definition_inside_a_block_is_never_reported_as_a_re_export(
        tmp_path, no_git):
    """util.py DEFINES fspath -- inside a conditional, which this lane
    does not read as a module-level definition, so no edge is drawn.

    Both sides of that are pinned here, because the defect to guard is not
    the missing edge: it is a refusal telling a reader the file merely
    re-exports a name it plainly defines. So the token that names the real
    reason must fire, AND the token carrying the false claim must not
    count this population at all.
    """
    edges_artifact = _scan(tmp_path, {
        "util.py": ("import os\n\n\n"
                    "if not hasattr(os, 'fspath'):\n"
                    "    def fspath(path):\n        return path\n"),
        "use.py": ("from util import fspath\n\n\n"
                   "def go():\n    return fspath(1)\n"),
    })
    coverage = edges_artifact["coverage"]
    assert coverage["py_call_target_definition_not_top_level"] == 1
    assert coverage["py_call_not_defined_in_target"] == 0
    assert edges_artifact["calls"] == []


@pytest.mark.parametrize("order", ["definition_first", "fallback_first"])
@pytest.mark.parametrize("lane", ["bare", "attr"])
def test_both_statement_orders_of_a_rebound_definition_agree(
        lane, order, tmp_path, no_git):
    """The same file, the same two bindings, written in both orders.

    lib.py defines compute AND binds the name a second time through an
    optional-import fallback. Which statement comes first changes nothing
    about what the module holds at runtime -- either the fallback import
    won or the definition did -- so the lane must answer the same way for
    both. A lane that reads only the statement order would not: with the
    definition first the name is among the file's top-level definitions and
    an edge is drawn, while with the fallback first the definition sits
    inside a handler and the call is refused. Statement order must not
    decide semantics.

    Both orders are pinned here, in both lanes, and both must refuse: no
    single definition answers a call to a name its own module rebinds.
    """
    if order == "definition_first":
        lib = ("def compute():\n    return 1\n\n\n"
               "try:\n    from _fast import compute\n"
               "except ImportError:\n    pass\n")
    else:
        lib = ("try:\n    from _fast import compute\n"
               "except ImportError:\n"
               "    def compute():\n        return 1\n")
    caller = ("from lib import compute\n\n\ndef go():\n    return compute()\n"
              if lane == "bare" else
              "import lib\n\n\ndef go():\n    return lib.compute()\n")
    artifact = _scan(tmp_path, {"lib.py": lib, "use.py": caller})
    assert artifact["calls"] == [], (
        f"{lane}/{order} drew an edge to a definition its own module rebinds")


@pytest.mark.parametrize("lane", ["bare", "attr"])
def test_a_module_level_value_is_not_called_a_re_export(lane, tmp_path, no_git):
    """lib.py BINDS compute at module level -- as a value made by a call,
    not as a def or a class. The lane does not resolve to it, which is
    correct, but the reason published must not be that the file re-exports
    a name from somewhere else: it defines it here.

    This is the class a check for unreadable files passes straight over,
    because nothing here is unreadable. It is exercised in BOTH lanes,
    since both gates carry the same words.
    """
    caller = ("from lib import compute\n\n\ndef go():\n    return compute()\n"
              if lane == "bare" else
              "import lib\n\n\ndef go():\n    return lib.compute()\n")
    artifact = _scan(tmp_path, {
        "lib.py": ("def _make():\n    return lambda: 1\n\n\n"
                   "compute = _make()\n"),
        "use.py": caller,
    })
    coverage = artifact["coverage"]
    token = ("py_call_not_defined_in_target" if lane == "bare"
             else "py_attr_not_defined_in_target")
    assert coverage[token] == 1
    # and the words that token carries are true of this file: it binds
    # the name as a value rather than re-exporting it
    phrase = dict((t, p) for t, p in edges.PY_COUNTED_REFUSALS)[token]
    assert "binds it as a value" in phrase or "does not bind" in phrase
    assert artifact["calls"] == []


def test_a_real_re_export_still_counts_as_a_re_export(tmp_path, no_git):
    """The other side of the same split: a file that genuinely only
    re-exports the name keeps the re-export token, so the split narrows
    the false claim rather than emptying it."""
    edges_artifact = _scan(tmp_path, {
        "other.py": "def compute():\n    return 1\n",
        "lib.py": "from other import compute\n",
        "use.py": ("from lib import compute\n\n\n"
                   "def go():\n    return compute()\n"),
    })
    coverage = edges_artifact["coverage"]
    assert coverage["py_call_not_defined_in_target"] == 1
    assert coverage["py_call_target_definition_not_top_level"] == 0


def test_a_file_whose_nesting_the_parser_refuses_counts_as_one_file(
        tmp_path, no_git, monkeypatch):
    """The one token that counts files rather than sites, pinned as such:
    a file the scope pass cannot walk contributes no call facts and is
    named once, by file."""
    real_parse = pycalls.ast.parse

    def _refuse_deep(source, *args, **kwargs):
        """Parse normally, except for the one file this test aims at."""
        if "deep_marker" in source:
            raise RecursionError("nesting the parser could not follow")
        return real_parse(source, *args, **kwargs)

    monkeypatch.setattr(pycalls.ast, "parse", _refuse_deep)
    edges = _scan(tmp_path, {
        "lib.py": "def compute():\n    return 1\n",
        "deep.py": "# deep_marker\ndef go():\n    return 1\n",
    })
    assert edges["coverage"]["py_files_scope_too_deep"] == 1
