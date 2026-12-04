"""Tests for the ast-based Python bare-name call-edge pass.

An edge is emitted ONLY when the callee name at a bare-name call site is
BOUND, in the caller's own file, by a statically-resolved repo import --
AND that binding's target is the name's repo-unique definer (module
function or class method; edges.py's existing ambiguous-drop law). A
same-file def binds the name too, but always resolves back to the
caller itself, so it self-skips and never yields an edge (no dedicated
same-file-names guard is needed: the resolved_uid==caller_uid and
ambiguous-drop clauses already cover every real case). Name-match-without-binding is
banned. Attribute/method calls are dropped entirely, never guessed.

Two layers: (1) unit tests directly on ambitgraph.pycalls.extract_py_file_facts
(fast, precise -- proves the ast extraction itself, independent of
aggregation); (2) integration tests on the real edges_artifact built from
tests/fixtures/pycalls/, a tree authored for this suite (never copied from
a real corpus -- the six MUST-NEVER-EMIT shapes are SYNTHETIC reproductions
of six known false attributions, named after them; real corpora are never
suite fixtures).
"""
from pathlib import Path

import pytest

from ambitgraph.config import ScanConfig
from ambitgraph.inventory import build_inventory
from ambitgraph import symbols, edges, pycalls

FIX = Path(__file__).parent / "fixtures" / "pycalls"


def _by(rows, **kv):
    for r in rows:
        if all(r.get(k) == v for k, v in kv.items()):
            return r
    return None


@pytest.fixture(scope="module")
def edges_artifact(tmp_path_factory):
    root = tmp_path_factory.mktemp("pycalls_repo")
    import shutil
    shutil.copytree(FIX, root, dirs_exist_ok=True)
    cfg = ScanConfig()
    inv = build_inventory(root, cfg)
    sym_artifact = symbols.build_symbols_artifact(root, inv["manifest"], cfg)
    return edges.build_edges_artifact(root, sym_artifact, cfg)


# ===========================================================================
# Layer 1 -- ambitgraph.pycalls.extract_py_file_facts, unit-level
# ===========================================================================

def test_u01_module_function_is_definer():
    facts = pycalls.extract_py_file_facts(
        "def crossFileHelper(x):\n    return x\n", min_name_len=4)
    assert facts.definer_names == {"crossFileHelper"}
    assert facts.parse_error is False


def test_u02_class_method_is_a_definer_too():
    facts = pycalls.extract_py_file_facts(
        "class Foo:\n    def range(self):\n        return []\n",
        min_name_len=4)
    assert "range" in facts.definer_names


def test_u03_property_decorated_method_still_a_definer():
    """The wire_payload false attribution: a @property method is still a
    plain ast.FunctionDef -- the decorator does not hide it."""
    facts = pycalls.extract_py_file_facts(
        "class RoomCatalogEntry:\n"
        "    @property\n"
        "    def wire_payload(self):\n"
        "        return None\n",
        min_name_len=4)
    assert "wire_payload" in facts.definer_names


def test_u04_nested_def_inside_a_function_is_neither_module_nor_method():
    facts = pycalls.extract_py_file_facts(
        "def outer():\n"
        "    def innerHelper():\n"
        "        return 1\n"
        "    return innerHelper()\n",
        min_name_len=4)
    assert "innerHelper" not in facts.definer_names
    # the call site to innerHelper() is still recorded as a bare-name call
    # (aggregation drops it later for lack of a definer, not extraction)
    assert ("innerHelper", 4) in facts.call_sites


def test_u05_plain_from_import_binding_captured_with_dots_and_remainder():
    facts = pycalls.extract_py_file_facts(
        "from helper_mod import crossFileHelper\n", min_name_len=4)
    assert facts.import_bindings["crossFileHelper"] == ("", "helper_mod", "crossFileHelper")


def test_u06_aliased_import_binds_the_alias_to_the_original_name():
    facts = pycalls.extract_py_file_facts(
        "from helper_mod import crossFileHelper as aliasedHelper\n",
        min_name_len=4)
    assert facts.import_bindings["aliasedHelper"] == ("", "helper_mod", "crossFileHelper")
    assert "crossFileHelper" not in facts.import_bindings


def test_u07_relative_import_dots_captured_by_level():
    facts = pycalls.extract_py_file_facts(
        "from .sibling_target import relHelper\n", min_name_len=4)
    assert facts.import_bindings["relHelper"] == (".", "sibling_target", "relHelper")


def test_u08_star_import_is_never_a_known_binding():
    facts = pycalls.extract_py_file_facts(
        "from somewhere import *\n\n\ndef use():\n    thing()\n", min_name_len=4)
    assert facts.import_bindings == {}


def test_u09_plain_import_x_binds_nothing_this_slice():
    """`import X` binds only `X`; `X.name` is out of scope -- and a bare
    `X()` call would need X itself in import_bindings, which this pass
    never records for a plain `import` statement (only from-imports)."""
    facts = pycalls.extract_py_file_facts(
        "import stagecast\n\n\ndef use():\n    stagecast.open_stage_link()\n",
        min_name_len=4)
    assert facts.import_bindings == {}


def test_u10_attribute_call_never_becomes_a_call_site():
    facts = pycalls.extract_py_file_facts(
        "def use(obj):\n"
        "    obj.attrOnlyHelper()\n"
        "    return obj.foo.bar()\n",
        min_name_len=4)
    assert facts.call_sites == []


def test_u11_dynamic_call_target_never_becomes_a_call_site():
    facts = pycalls.extract_py_file_facts(
        "def use(factory):\n"
        "    return factory()()\n",   # call-of-a-call: outer func is a Call
        min_name_len=4)
    names = [n for n, _ in facts.call_sites]
    assert names == ["factory"]        # only the inner bare-name call counts


def test_u12_call_site_below_min_name_len_excluded():
    facts = pycalls.extract_py_file_facts("def use():\n    abc(1)\n", min_name_len=4)
    assert facts.call_sites == []


def test_u13_unparseable_source_sets_parse_error_and_stays_empty():
    facts = pycalls.extract_py_file_facts("def broken(:\n", min_name_len=4)
    assert facts.parse_error is True
    assert facts.definer_names == set()
    assert facts.call_sites == []


# ===========================================================================
# Layer 2 -- the real edges_artifact (integration; edges.py aggregation)
# ===========================================================================

def test_i01_cross_file_import_confirmed_edge_is_emitted(edges_artifact):
    edge = _by(edges_artifact["calls"], caller_unit="caller_import.py",
              callee_unit="helper_mod.py")
    assert edge is not None
    assert edge["n_sites"] == 2
    assert edge["first_site"] == 5
    assert edge["via_symbols"] == ["crossFileHelper"]


def test_i02_aliased_import_resolves_to_the_original_definer(edges_artifact):
    edge = _by(edges_artifact["calls"], caller_unit="caller_alias.py",
              callee_unit="helper_mod.py")
    assert edge is not None
    # via_symbols records the CALLEE's own symbol name
    # (what helper_mod.py actually defines), never the caller's local
    # alias -- "via aliasedHelper" would point a reader at a name
    # helper_mod.py does not define at all.
    assert edge["via_symbols"] == ["crossFileHelper"]


def test_i03_same_file_def_call_produces_no_edge_self_skip(edges_artifact):
    """same_file.py also self-imports the name it
    defines (`from same_file import sameFileHelper`) specifically so this
    test binds to the mechanism that actually prevents the self-edge --
    the resolved_uid==caller_uid clause in build_call_graph's Python loop
    -- rather than passing vacuously because no import exists at all (the
    no-import case is already caught by the "binding is None" clause).
    Mutation-verified: with the resolved_uid==caller_uid check removed,
    _resolve_python_import below resolves the self-import straight back
    to same_file.py, sameFileHelper is same_file.py's own repo-unique
    definer, and this test goes red -- a genuine self-edge would emit."""
    assert _by(edges_artifact["calls"], caller_unit="same_file.py") is None
    # direct proof the guard's precondition is real: the self-import
    # genuinely resolves back to the caller itself (not to nothing, not
    # to some other file) -- so the resolved_uid==caller_uid clause is
    # the one actually doing the work here, not an accident of
    # unresolved-import bookkeeping.
    resolved_uid, ok = edges._resolve_python_import(
        "", "same_file", "same_file.py", {"same_file.py"})
    assert ok is True and resolved_uid == "same_file.py"


def test_i04_name_matching_a_real_unique_definer_but_never_bound_is_dropped(edges_artifact):
    """The general law the six shapes are instances of: a real, globally-
    unique repo definer (unbound_def.py's trulyUnbound) exists, but the
    caller never imports or defines it -- name-match-without-binding."""
    assert _by(edges_artifact["calls"], caller_unit="unbound_caller.py") is None
    # companion: prove trulyUnbound is a REAL repo-unique definer, so the
    # negative result above is "correctly refused a real target", not
    # vacuously true because no such definer exists anywhere.
    facts = pycalls.extract_py_file_facts(
        (FIX / "unbound_def.py").read_text(encoding="utf-8"), 4)
    assert "trulyUnbound" in facts.definer_names


def test_i05_a_correct_import_resolves_an_ambiguous_name(edges_artifact):
    """ambig_caller.py imports ambiguousHelper from ambig_def_a, which
    defines it: the call lands on ambig_def_a.py although ambig_def_b.py
    defines the same name, and the name is still reported ambiguous."""
    row = _by(edges_artifact["calls"], caller_unit="ambig_caller.py")
    assert row["callee_unit"] == "ambig_def_a.py"
    assert "ambiguousHelper" in edges_artifact["coverage"]["ambiguous_sample"] \
        or edges_artifact["coverage"]["ambiguous_names"] >= 1
    # direct proof against the raw Python definer pool, not just the aggregate
    definer = edges.build_py_definer_map(
        py_facts={
            "ambig_def_a.py": pycalls.extract_py_file_facts(
                (FIX / "ambig_def_a.py").read_text(encoding="utf-8"), 4),
            "ambig_def_b.py": pycalls.extract_py_file_facts(
                (FIX / "ambig_def_b.py").read_text(encoding="utf-8"), 4),
        })
    assert definer["ambiguousHelper"] == {"ambig_def_a.py", "ambig_def_b.py"}


def test_i06_attribute_calls_never_produce_an_edge_even_when_imported_and_unique(edges_artifact):
    assert _by(edges_artifact["calls"], caller_unit="attr_caller.py") is None
    # companion: prove the negative result is not vacuous "nothing was
    # ever bound" -- attrOnlyHelper genuinely IS imported (a real,
    # resolvable binding exists) and yet never becomes a call_sites entry
    # at all, because obj.attrOnlyHelper()/Obj.attrOnlyHelper(obj) are
    # attribute accesses -- the structural ast.Name filter, not a missing
    # binding, is what refuses this one.
    facts = pycalls.extract_py_file_facts(
        (FIX / "attr_caller.py").read_text(encoding="utf-8"), 4)
    assert "attrOnlyHelper" in facts.import_bindings
    assert facts.call_sites == []


def test_i07_a_method_of_the_same_name_does_not_block_a_correct_import(edges_artifact):
    """The definer pool still includes class methods, so methodClash is
    reported ambiguous; but method_caller.py imports it from
    func_definer.py, which defines it at module level, so the call lands
    there -- the import names the file, a same-named method elsewhere
    cannot."""
    row = _by(edges_artifact["calls"], caller_unit="method_caller.py")
    assert row["callee_unit"] == "func_definer.py"
    raw = (FIX / "method_definer.py").read_text(encoding="utf-8")
    facts = pycalls.extract_py_file_facts(raw, min_name_len=4)
    assert "methodClash" in facts.definer_names   # proves the method WAS seen


def test_i08_call_site_below_min_call_name_len_never_edges(edges_artifact):
    assert _by(edges_artifact["calls"], caller_unit="short_name_caller.py") is None
    # companion: prove the reason is the CALL SITE's length, not a missing
    # import -- "abc" IS a genuine, resolvable import binding (imports are
    # never length-filtered), but at 3 characters it never even reaches
    # call_sites (MIN_CALL_NAME_LEN gates ast.Call recording itself).
    facts = pycalls.extract_py_file_facts(
        (FIX / "short_name_caller.py").read_text(encoding="utf-8"), 4)
    assert "abc" in facts.import_bindings
    assert facts.call_sites == []


def test_i09_relative_import_resolves_via_existing_python_import_law(edges_artifact):
    edge = _by(edges_artifact["calls"], caller_unit="pkg/relative_caller.py",
              callee_unit="pkg/sibling_target.py")
    assert edge is not None
    assert edge["via_symbols"] == ["relHelper"]


# ===========================================================================
# The six MUST-NEVER-EMIT fixtures -- synthetic reproductions of the six
# known false attributions.
# ===========================================================================

def test_m01_builtin_range_shadowed_by_a_method_never_edges(edges_artifact):
    assert _by(edges_artifact["calls"], caller_unit="shadow_range_caller.py") is None
    facts = pycalls.extract_py_file_facts(
        (FIX / "shadow_range_def.py").read_text(encoding="utf-8"), 4)
    assert "range" in facts.definer_names          # the shadow WAS extracted


def test_m02_builtin_next_shadowed_by_a_method_never_edges(edges_artifact):
    assert _by(edges_artifact["calls"], caller_unit="shadow_next_caller.py") is None
    facts = pycalls.extract_py_file_facts(
        (FIX / "shadow_next_def.py").read_text(encoding="utf-8"), 4)
    assert "next" in facts.definer_names


def test_m03_mock_call_shadowed_by_a_method_never_edges(edges_artifact):
    """unittest.mock.call() misattributed to router.py's `def call(self)`."""
    assert _by(edges_artifact["calls"], caller_unit="shadow_call_caller.py") is None
    facts = pycalls.extract_py_file_facts(
        (FIX / "shadow_call_def.py").read_text(encoding="utf-8"), 4)
    assert "call" in facts.definer_names


def test_m04_stdlib_datetime_shadowed_by_a_function_never_edges(edges_artifact):
    assert _by(edges_artifact["calls"], caller_unit="shadow_datetime_caller.py") is None
    # The shadowing definition is extracted too, as in m01/m02/m03/m05/m06.
    facts = pycalls.extract_py_file_facts(
        (FIX / "shadow_datetime_def.py").read_text(encoding="utf-8"), 4)
    assert "datetime" in facts.definer_names


def test_m05_third_party_import_never_edges_even_if_a_repo_def_shares_the_name(edges_artifact):
    """The external-module case: stagecast.open_stage_link is external, so
    the import binding fails to resolve -- even though shadow_stage_helper.py happens
    to define a repo-unique function with the exact same name."""
    assert _by(edges_artifact["calls"], caller_unit="shadow_stage_caller.py") is None
    facts = pycalls.extract_py_file_facts(
        (FIX / "shadow_stage_helper.py").read_text(encoding="utf-8"), 4)
    assert "open_stage_link" in facts.definer_names   # a real, unique repo def --
    # and STILL correctly excluded, because the caller's binding is external.


def test_m06_property_method_misattributed_to_an_unbound_bare_call_never_edges(edges_artifact):
    assert _by(edges_artifact["calls"], caller_unit="shadow_payload_caller.py") is None
    facts = pycalls.extract_py_file_facts(
        (FIX / "shadow_payload_def.py").read_text(encoding="utf-8"), 4)
    assert "wire_payload" in facts.definer_names


# ===========================================================================
# The blind sentence: it states which Python calls the artifact reads and
# which it never reads
# ===========================================================================

def test_b01_blind_sentence_states_which_python_calls_are_read(edges_artifact):
    """The sentence names the Python calls that draw an edge and the ones
    that never do."""
    blind = " ".join(edges_artifact["coverage"]["blind"])
    assert "Python calls" in blind
    assert "object" in blind.lower()
    assert "JavaScript" in blind


def test_b02_blind_sentence_names_every_measured_drop_class(edges_artifact):
    """Every class of Python call the lanes do not draw is named in plain
    words: calls on an object or a call's result, dynamic targets, a name
    the imported file only re-exports, a name the calling scope rebinds or
    binds twice, a TYPE_CHECKING-only import, and an unparseable file.
    Classes, never a corpus number (the numbers live in evidence, not in a
    shipped sentence)."""
    blind = " ".join(edges_artifact["coverage"]["blind"])
    low = blind.lower()
    assert "object" in low and "subscript" in low
    assert "dynamic" in low
    assert "re-export" in low
    assert "parse" in low
    assert "rebinds" in low or "rebound" in low
    assert "type_checking" in low
    assert "JavaScript" in blind
    # sentences state classes, not corpus numbers -- no thousands-grouped
    # measured count (e.g. "23,690", "40,123") anywhere. A small incidental
    # digit in illustrative prose ("0 calls", "MyClass()") is not a corpus
    # number and is not what this guards against.
    import re
    assert re.search(r"\d{1,3}(?:,\d{3})+", blind) is None


def test_b03_blind_sentence_never_implies_a_same_file_def_can_yield_an_edge(edges_artifact):
    """The parenthetical "(a statically-resolved repo import or a
    same-file def)" would read as if either route could produce an
    edge -- a same-file call always self-skips and NEVER does. The
    sentence must describe what an edge CAN come from (a repo
    import resolving to another file), not list a same-file def as a
    second, equally-valid route."""
    blind = " ".join(edges_artifact["coverage"]["blind"])
    assert "or a same-file def)" not in blind
    assert "never yields an edge" in blind or "self-skip" in blind.lower()


# ===========================================================================
# Unparseable files are counted and named, not silently consumed by
# edges.py's `if facts.parse_error: continue`.
# ===========================================================================

def _build_artifact(root):
    cfg = ScanConfig()
    inv = build_inventory(root, cfg)
    sym_artifact = symbols.build_symbols_artifact(root, inv["manifest"], cfg)
    return edges.build_edges_artifact(root, sym_artifact, cfg)


def test_p01_one_unparseable_file_is_named_and_counted(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "good.py").write_text("def helper():\n    return 1\n", encoding="utf-8")
    (root / "broken.py").write_text("def broken(:\n", encoding="utf-8")
    art = _build_artifact(root)
    assert art["coverage"]["parse_errors"] == 1
    assert art["coverage"]["parse_error_files"] == ["broken.py"]
    assert "parse_error_files_omitted" not in art["coverage"]


def test_p02_parse_error_file_list_capped_with_stated_remainder(tmp_path):
    """The caps-state-their-remainder idiom (edges.AMBIGUOUS_SAMPLE_CAP /
    codelib.py's excluded_files_omitted): parse_errors stays the TRUE
    total, parse_error_files is capped, and parse_error_files_omitted
    names exactly what the cap cut -- only once the cap actually bites."""
    root = tmp_path / "repo"
    root.mkdir()
    cap = edges.PARSE_ERROR_SAMPLE_CAP
    n_broken = cap + 5
    for i in range(n_broken):
        (root / f"broken{i:03d}.py").write_text("def broken(:\n", encoding="utf-8")
    art = _build_artifact(root)
    assert art["coverage"]["parse_errors"] == n_broken
    assert len(art["coverage"]["parse_error_files"]) == cap
    assert art["coverage"]["parse_error_files_omitted"] == n_broken - cap
    assert art["coverage"]["parse_error_files"] == sorted(art["coverage"]["parse_error_files"])


# ===========================================================================
# A root-level file's `from ..other import x` requests one hop ABOVE
# the manifest root, which does not exist. Must fail closed (0 edges),
# never clamp to the root as if that were a smaller, valid level.
# ===========================================================================

def test_o01_root_level_relative_import_beyond_manifest_root_fails_closed(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "o_relative_escape.py").write_text(
        "from ..other import someHelper\n\n\ndef use():\n    someHelper()\n",
        encoding="utf-8")
    (root / "other.py").write_text("def someHelper():\n    return 1\n", encoding="utf-8")
    art = _build_artifact(root)
    assert _by(art["calls"], caller_unit="o_relative_escape.py") is None
    include_row = _by(art["includes"], src_file="o_relative_escape.py")
    assert include_row is not None
    assert include_row["resolved"] is False


def test_o02_python_relative_base_returns_none_beyond_manifest_root():
    """Direct pin on the mechanism: a root-level file's own directory has
    zero real path components, so even ONE hop above it (level=2, "from
    .. import x" or deeper) must return None, never clamp to "" as if
    level=1 had been requested. A file one directory deep tolerates
    exactly one hop before the same refusal fires."""
    assert edges._python_relative_base("root_level.py", level=2) is None
    assert edges._python_relative_base("sub/child.py", level=2) == ""
    assert edges._python_relative_base("sub/child.py", level=3) is None
