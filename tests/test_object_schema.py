"""results/object_schema.json -- what a scan can prove about a repository's objects.

The Library draws a class as a schema box: its name, its fields with their
types, its methods, the bases it declares. This suite pins what one file proves
on its own; what the whole run resolves -- which base is which class, who
subclasses whom, how deep a chain runs, and what each subclass keeps,
redefines, adds and declines; and the records no `class` statement declares.

Every test names one fact a drawing needs and reads it out of the artifact, not
out of the walker, so the seam the page actually consumes is the seam under test.
"""
import ast
import json

from ambitgraph import objects
from ambitgraph import symbols as sym
from ambitgraph.config import ScanConfig
from ambitgraph.inventory import build_inventory

MODELS = '''"""Models."""
import abc
from dataclasses import dataclass


class Wire(abc.ABC):
    """A base nobody instantiates."""
    name: str = ""

    def validate(self):
        raise NotImplementedError


@dataclass
class EdgeEvent(Wire):
    """One edge between two seats."""
    seat_a: str
    seat_b: str = "b"
    count = 0

    def validate(self):
        return True

    def _private(self):
        return None


class Plain:
    """A class with no bases at all."""
'''

STYLESHEET = "body { margin: 0; }\n"

# A language the engine HAS a grammar for and this lane does not shape. The
# stylesheet beside it has no grammar at all, which is a different state: it is
# not a language this scan failed to shape, it is not a language to this scan.
SERVICE_JAVA = "public class Service {\n    public void run() {}\n}\n"


def _artifact(tmp_path):
    """Scan a three-file repository and return its object-schema artifact."""
    root = tmp_path / "repo"
    (root / "app").mkdir(parents=True)
    (root / "app" / "models.py").write_text(MODELS, encoding="utf-8")
    (root / "app" / "Service.java").write_text(SERVICE_JAVA, encoding="utf-8")
    (root / "app" / "page.css").write_text(STYLESHEET, encoding="utf-8")
    cfg = ScanConfig()
    inventory = build_inventory(root, cfg)
    return objects.build_object_schema_artifact(
        root, inventory["manifest"], cfg, generated_at="2026-01-01T00:00:00Z")


def _by_name(artifact):
    """The artifact's object rows, indexed by class name."""
    return {row["name"]: row for row in artifact["objects"]}


def test_a_class_row_carries_the_bases_it_declares_in_declaration_order(tmp_path):
    rows = _by_name(_artifact(tmp_path))
    assert rows["EdgeEvent"]["bases"] == ["Wire"]
    assert rows["Wire"]["bases"] == ["abc.ABC"]


def test_a_class_with_no_bases_says_so_with_an_empty_list(tmp_path):
    """An empty list is a measured zero; a missing key would be silence."""
    rows = _by_name(_artifact(tmp_path))
    assert rows["Plain"]["bases"] == []


def test_a_class_row_carries_its_decorators_as_written(tmp_path):
    rows = _by_name(_artifact(tmp_path))
    assert rows["EdgeEvent"]["decorators"] == ["dataclass"]
    assert rows["Plain"]["decorators"] == []


def test_a_class_row_lists_its_methods_with_their_visibility(tmp_path):
    rows = _by_name(_artifact(tmp_path))
    methods = {method["name"]: method for method in rows["EdgeEvent"]["methods"]}
    assert methods["validate"]["visibility"] == "public"
    assert methods["_private"]["visibility"] == "private"
    # the def_line is what a method's own drawing is found by
    assert methods["validate"]["def_line"] == MODELS.splitlines().index(
        "    def validate(self):", 15) + 1


def test_a_class_row_lists_its_fields_with_the_types_they_declare(tmp_path):
    rows = _by_name(_artifact(tmp_path))
    fields = {field["name"]: field for field in rows["EdgeEvent"]["fields"]}
    assert fields["seat_a"]["type"] == "str"
    assert fields["seat_b"]["type"] == "str"
    # an unannotated field is still a field; its type is absent, not guessed
    assert fields["count"]["type"] is None


def test_a_class_whose_method_only_raises_not_implemented_is_abstract(tmp_path):
    rows = _by_name(_artifact(tmp_path))
    assert rows["Wire"]["abstract"] is True
    assert rows["EdgeEvent"]["abstract"] is False
    assert rows["Plain"]["abstract"] is False


def test_every_row_says_it_is_a_class_and_where_it_is(tmp_path):
    rows = _by_name(_artifact(tmp_path))
    assert rows["EdgeEvent"]["kind"] == "class"
    assert rows["EdgeEvent"]["unit"] == "app/models.py"
    assert rows["EdgeEvent"]["def_line"] == MODELS.splitlines().index(
        "class EdgeEvent(Wire):") + 1


def test_rows_are_sorted_by_unit_then_definition_line(tmp_path):
    artifact = _artifact(tmp_path)
    keys = [(row["unit"], row["def_line"]) for row in artifact["objects"]]
    # non-empty first: an empty list is sorted, so the order claim would hold
    # over nothing and this test would pin nothing at all
    assert keys
    assert keys == sorted(keys)


def test_a_language_the_lane_cannot_shape_is_present_but_not_shaped(tmp_path):
    """The absence rule: Java is a language this engine reads and this lane
    does not shape, so it is counted as PRESENT and left out of
    languages_shaped -- the page then says, once per file, that this scan does
    not read structure for it, instead of drawing an empty box.
    """
    coverage = _artifact(tmp_path)["coverage"]
    assert coverage["languages_present"]["java"] == 1
    assert "java" not in coverage["languages_shaped"]
    assert coverage["languages_shaped"] == ["py"]


def test_a_file_whose_extension_has_no_grammar_is_not_counted_as_a_language(tmp_path):
    """A stylesheet is not a language this scan failed to shape; it is not a
    language to this scan at all. Counting it among languages_present would
    make the page promise structure for something that has no grammar here --
    two different absences, told apart.
    """
    coverage = _artifact(tmp_path)["coverage"]
    # the cell must have counted something, or "css is not in it" is true of an
    # empty cell and says nothing about how this scan treats a stylesheet
    assert coverage["languages_present"]
    assert "css" not in coverage["languages_present"]


def test_a_row_joins_the_symbol_artifact_by_unit_and_definition_line(tmp_path):
    """The join the contract specifies. A method's own flow and doc are found
    in the symbol rows by (unit, def_line), so every class row's coordinate
    must name a real class symbol.
    """
    artifact = _artifact(tmp_path)
    symbol_lines = {row["line"] for row in sym.extract_python_symbols(MODELS)
                    if row["kind"] == "class"}
    # an empty row list satisfies "every row joins" vacuously, so the join is
    # only a claim once there are rows making it
    assert artifact["objects"]
    for row in artifact["objects"]:
        assert row["def_line"] in symbol_lines


def test_the_artifact_is_json_and_carries_the_scans_shared_stamp(tmp_path):
    artifact = _artifact(tmp_path)
    assert artifact["generated"] == "2026-01-01T00:00:00Z"
    # an empty artifact round-trips too, so the round-trip is only a claim
    # about THIS artifact once it carries rows
    assert artifact["objects"]
    # it is written to disk as json, so it must round-trip as written
    assert json.loads(json.dumps(artifact)) == artifact


# ===========================================================================
# The run-level half: which base resolves to which unit, who subclasses whom,
# and how deep a chain runs. None of this is answerable from one file, so the
# fixture below is three files that import each other.
# ===========================================================================

BASE_PY = '''"""The bases."""


class Wire:
    """A base with two methods."""

    label: str = ""

    def validate(self):
        return True

    def send(self):
        return self.label.upper()


class Mixin:
    """A second base, so declaration order can be read."""

    def decorate(self):
        return None
'''

LINKED_MODELS_PY = '''"""Models that inherit across files."""
from app.base import Wire, Mixin


class EdgeEvent(Wire, Mixin):
    """Two resolved parents, in the order written."""

    def validate(self):
        return False

    def stamp(self):
        return "stamped"


class Orphan(SomethingNobodyDeclared):
    """A base this run cannot resolve."""


class Refuser(Wire):
    """Refuses a member it inherits."""

    def send(self):
        raise NotImplementedError


class Emptier(Wire):
    """Returns a constant emptiness where the base computed."""

    def send(self):
        return []


class Holder:
    """Holds wires by composition rather than inheriting them."""

    one: Wire
    several: list[Wire]
    maybe: Wire | None
    plain: str
'''

DEEP_PY = '''"""A third level."""
from app.models import EdgeEvent


class Deeper(EdgeEvent):
    """Two resolved bases above it."""
'''


def _linked_artifact(tmp_path):
    """Scan a repository whose classes inherit across three files."""
    root = tmp_path / "repo"
    (root / "app").mkdir(parents=True)
    (root / "app" / "base.py").write_text(BASE_PY, encoding="utf-8")
    (root / "app" / "models.py").write_text(LINKED_MODELS_PY, encoding="utf-8")
    (root / "app" / "deep.py").write_text(DEEP_PY, encoding="utf-8")
    cfg = ScanConfig()
    inventory = build_inventory(root, cfg)
    return objects.build_object_schema_artifact(
        root, inventory["manifest"], cfg, generated_at="2026-01-01T00:00:00Z")


def test_a_resolved_base_names_the_unit_and_line_it_was_declared_in(tmp_path):
    rows = _by_name(_linked_artifact(tmp_path))
    resolved = rows["EdgeEvent"]["bases_resolved"]
    assert [base["name"] for base in resolved] == ["Wire", "Mixin"], \
        "multiple inheritance must keep the order the class declares"
    assert resolved[0]["unit"] == "app/base.py"
    assert resolved[0]["def_line"] == BASE_PY.splitlines().index(
        "class Wire:") + 1


def test_a_base_the_run_cannot_resolve_is_named_rather_than_dropped(tmp_path):
    """A tree short a parent with no word said is the failure this prevents."""
    rows = _by_name(_linked_artifact(tmp_path))
    assert rows["Orphan"]["bases_unresolved"] == ["SomethingNobodyDeclared"]
    assert rows["Orphan"]["bases_resolved"] == []
    # and a class whose bases all resolve says so with an empty list
    assert rows["EdgeEvent"]["bases_unresolved"] == []


def test_subclasses_are_the_inverse_and_computed_once(tmp_path):
    rows = _by_name(_linked_artifact(tmp_path))
    # every class in the fixture that names Wire as a base, and only those
    assert {child["name"] for child in rows["Wire"]["subclasses"]} == {
        "EdgeEvent", "Refuser", "Emptier"}
    assert [child["name"] for child in rows["EdgeEvent"]["subclasses"]] == ["Deeper"]
    assert rows["Wire"]["subclasses"][0]["unit"] == "app/models.py"
    # a class nobody inherits says so with an empty list, not a missing key
    assert rows["Deeper"]["subclasses"] == []


def test_depth_is_the_longest_chain_of_resolved_bases(tmp_path):
    rows = _by_name(_linked_artifact(tmp_path))
    assert rows["Wire"]["depth"] == 0
    assert rows["Mixin"]["depth"] == 0
    assert rows["EdgeEvent"]["depth"] == 1
    assert rows["Deeper"]["depth"] == 2


def test_a_class_with_an_unresolved_base_carries_the_depth_it_can_prove(tmp_path):
    """The chain is cut, not guessed: depth counts what resolved, and the
    unresolved parent is named so the page can say the chain is cut.
    """
    rows = _by_name(_linked_artifact(tmp_path))
    assert rows["Orphan"]["depth"] == 0
    assert rows["Orphan"]["bases_unresolved"]


# ===========================================================================
# What a subclass KEPT beside what it changed, and what a class holds rather
# than inherits. Four labelled dispositions, all emitted by the engine: the
# page cannot compute them, because whenever a base sits outside the scanned
# scope the page does not hold its member list and would print a confident
# wrong answer exactly there.
# ===========================================================================

def test_an_override_names_the_base_it_came_from(tmp_path):
    rows = _by_name(_linked_artifact(tmp_path))
    overrides = {entry["method"]: entry
                 for entry in rows["EdgeEvent"]["overrides"]}
    assert set(overrides) == {"validate"}
    assert overrides["validate"]["from"] == "Wire"
    assert overrides["validate"]["unit"] == "app/base.py"


def test_inherits_lists_base_members_the_class_does_not_redefine(tmp_path):
    rows = _by_name(_linked_artifact(tmp_path))
    # send and label come from Wire, decorate from Mixin; validate is redefined
    # and so belongs to overrides, not here
    assert rows["EdgeEvent"]["inherits"] == ["decorate", "label", "send"]


def test_adds_lists_members_no_resolved_base_has(tmp_path):
    rows = _by_name(_linked_artifact(tmp_path))
    assert rows["EdgeEvent"]["adds"] == ["stamp"]


def test_a_member_redefined_only_to_raise_not_implemented_is_declined(tmp_path):
    rows = _by_name(_linked_artifact(tmp_path))
    assert rows["Refuser"]["declines"] == ["send"]
    # a decline is still a redefinition, so it is an override as well
    assert [entry["method"] for entry in rows["Refuser"]["overrides"]] == ["send"]


def test_a_member_redefined_to_return_a_constant_emptiness_is_declined(tmp_path):
    rows = _by_name(_linked_artifact(tmp_path))
    assert rows["Emptier"]["declines"] == ["send"]


def test_a_plain_override_is_not_a_decline(tmp_path):
    """The narrow definition: only a refusal or a constant emptiness counts.
    EdgeEvent redefines validate with a real body, so declines stays empty
    rather than guessing at intent.
    """
    rows = _by_name(_linked_artifact(tmp_path))
    assert rows["EdgeEvent"]["declines"] == []


def test_composition_names_the_class_a_field_holds(tmp_path):
    rows = _by_name(_linked_artifact(tmp_path))
    holds = {entry["field"]: entry for entry in rows["Holder"]["holds"]}
    assert holds["one"]["class"] == "Wire"
    assert holds["one"]["unit"] == "app/base.py"
    assert holds["one"]["many"] is False


def test_a_container_annotation_is_many_and_an_optional_is_not(tmp_path):
    rows = _by_name(_linked_artifact(tmp_path))
    holds = {entry["field"]: entry for entry in rows["Holder"]["holds"]}
    assert holds["several"]["many"] is True
    # an optional is still one of the thing, not a collection of it
    assert holds["maybe"]["many"] is False


def test_an_annotation_naming_no_known_class_is_not_a_holds_row(tmp_path):
    """`plain: str` names no class this run declared, so it is a field and not
    a composition edge. Emitting it would draw a line to nothing.
    """
    rows = _by_name(_linked_artifact(tmp_path))
    assert "plain" not in {entry["field"] for entry in rows["Holder"]["holds"]}
    assert rows["Holder"]["holds"]


def test_a_class_with_no_resolved_base_has_no_dispositions_to_report(tmp_path):
    """Orphan's base could not be resolved, so its member list is unknown: it
    inherits and overrides nothing the scan can name, and it carries no adds
    at all. An empty adds list would assert that no base has its members,
    which nothing here has measured.
    """
    rows = _by_name(_linked_artifact(tmp_path))
    assert rows["Orphan"]["inherits"] == []
    assert "adds" not in rows["Orphan"]
    assert rows["Orphan"]["overrides"] == []
    assert rows["Orphan"]["bases_unresolved"] == ["SomethingNobodyDeclared"]


# ===========================================================================
# Objects no `class` statement declares, and the per-package counts. A record
# is a stable field set built in one place and read in many: in a codebase that
# passes plain dictionaries between functions, those ARE the objects, and a
# schema view drawing only class statements would render nothing for them.
# Its own fixture, so none of the tests above pays for a change here.
# ===========================================================================

RECORD_BASE_PY = '''"""A base for the package's one inheritance relation."""


class Wire:
    """A base."""

    label: str = ""
'''

RECORD_MODELS_PY = '''"""One inheritance relation and one composition."""
from app.base import Wire


class Edge(Wire):
    """Inherits."""


class Box:
    """Holds."""

    item: Wire


def factory():
    """Declares a function-local class sharing a module-level name."""

    class Wire:
        """A twin no other module could ever import."""

    return Wire


class Confusable(Wire):
    """Its base must be the IMPORTED Wire, never the local twin above."""


class Mentioner:
    """A decorator merely MENTIONING the word must not mark this abstract."""

    @register("abstract widgets")
    def handle(self):
        return 1
'''

RECORDS_PY = '''"""Builds one shape twice and reads it in two functions."""


def build_left(x, y):
    return {"height": y, "label": "left", "width": x}


def build_right(x, y):
    return {"height": y * 2, "label": "right", "width": x * 2}


def area(node):
    return node["width"] * node["height"]


def describe(node):
    return node["label"], node["width"]


def once_only():
    return {"never_read": 1, "only_here": 2}


def build_unread_left():
    """Built twice, read nowhere -- the read floor's own case."""
    return {"alpha": 1, "beta": 2}


def build_unread_right():
    return {"alpha": 3, "beta": 4}
'''

BROKEN_PY = 'def broken(:\n    pass\n'

LONELY_PY = '''"""A package whose class has no relations at all."""


class Alone:
    """No bases, no composition."""
'''

THING_JAVA = "public class Thing {\n    public void run() {}\n}\n"


def _records_artifact(tmp_path):
    """Scan a repository with record shapes, relations, and an unshaped package."""
    root = tmp_path / "repo"
    (root / "app").mkdir(parents=True)
    (root / "lonely").mkdir(parents=True)
    (root / "web").mkdir(parents=True)
    (root / "app" / "base.py").write_text(RECORD_BASE_PY, encoding="utf-8")
    (root / "app" / "models.py").write_text(RECORD_MODELS_PY, encoding="utf-8")
    (root / "app" / "records.py").write_text(RECORDS_PY, encoding="utf-8")
    (root / "app" / "broken.py").write_text(BROKEN_PY, encoding="utf-8")
    (root / "lonely" / "plain.py").write_text(LONELY_PY, encoding="utf-8")
    (root / "web" / "Thing.java").write_text(THING_JAVA, encoding="utf-8")
    cfg = ScanConfig()
    inventory = build_inventory(root, cfg)
    return objects.build_object_schema_artifact(
        root, inventory["manifest"], cfg, generated_at="2026-01-01T00:00:00Z")


def _records(artifact):
    """The artifact's inferred record rows, by their field set."""
    return {tuple(field["name"] for field in row["fields"]): row
            for row in artifact["objects"] if row["kind"] == "record"}


def test_a_shape_built_twice_and_read_twice_becomes_a_record_row(tmp_path):
    records = _records(_records_artifact(tmp_path))
    assert ("height", "label", "width") in records
    row = records[("height", "label", "width")]
    assert row["kind"] == "record"
    # declared false marks it INFERRED, so no reader takes it for a declaration
    assert row["declared"] is False


def test_a_single_unread_literal_is_never_a_record(tmp_path):
    """The contract's floor: a shape built once and read nowhere is a literal,
    not an object passed around. Admitting it would draw a box for a line of
    data.
    """
    records = _records(_records_artifact(tmp_path))
    # records must have been admitted at all, or "this one was refused" is true
    # of an artifact that refused everything and pins nothing
    assert records
    assert ("never_read", "only_here") not in records


def test_a_record_row_names_every_place_it_is_constructed(tmp_path):
    records = _records(_records_artifact(tmp_path))
    row = records[("height", "label", "width")]
    lines = {(site["unit"], site["line"]) for site in row["constructed_at"]}
    assert len(lines) == 2
    assert all(unit == "app/records.py" for unit, _line in lines)
    assert row["unit"] == "app/records.py"
    assert row["evidence_line"] == min(line for _unit, line in lines)


def test_a_record_row_carries_the_two_numbers_the_page_ranks_by(tmp_path):
    records = _records(_records_artifact(tmp_path))
    row = records[("height", "label", "width")]
    assert row["built"] == 2
    assert row["read_at"] == 2


def test_a_record_field_says_how_its_value_was_seen(tmp_path):
    records = _records(_records_artifact(tmp_path))
    fields = {field["name"]: field
              for field in records[("height", "label", "width")]["fields"]}
    assert fields["label"]["seen_as"] == "string"
    # a computed value is not a literal, so its kind is absent, never guessed
    assert fields["width"]["seen_as"] is None
    assert fields["label"]["line"]


def test_the_artifact_states_the_rule_it_admitted_records_by(tmp_path):
    """A threshold applied silently is data a reader cannot know was withheld,
    so the artifact carries the rule it applied and the limit on its own number.
    """
    artifact = _records_artifact(tmp_path)
    admission = artifact["record_admission"]
    assert "read_at" in admission["rule"]
    assert "upper bound" in admission["read_at"].lower()


def test_the_artifact_carries_the_admission_rules_thresholds_as_numbers(tmp_path):
    """The rule's numbers travel as numbers beside its text, so a page can say
    the rule in its own words without parsing the text; the text is unchanged
    and states the same numbers.
    """
    admission = _records_artifact(tmp_path)["record_admission"]
    assert admission["thresholds"] == {
        "min_keys": objects.RECORD_MIN_KEYS, "min_reads": objects.RECORD_MIN_READS,
        "min_builds": objects.RECORD_MIN_BUILDS, "read_widely": objects.RECORD_READ_WIDELY,
        "keys_for_a_read": objects.RECORD_KEYS_FOR_A_READ}
    assert admission["rule"] == (
        "a dict literal whose every key is a plain string, with at least 2 keys, admitted "
        "when read_at >= 2 and (built >= 2 or read_at >= 3)")


def test_a_shaped_package_with_no_relations_still_gets_a_row(tmp_path):
    """A measured zero is PRESENT. Counting rows on a page cannot produce it:
    a package with zero relations and a package never shaped both yield an
    empty list, and those are different facts.
    """
    packages = {row["name"]: row for row in _records_artifact(tmp_path)["packages"]}
    assert packages["lonely"] == {"name": "lonely", "inheritance": 0,
                                  "composition": 0}


def test_a_package_the_lane_never_shaped_has_no_row_at_all(tmp_path):
    packages = {row["name"] for row in _records_artifact(tmp_path)["packages"]}
    assert "web" not in packages
    assert "app" in packages and "lonely" in packages


def test_the_packages_block_counts_inheritance_and_composition(tmp_path):
    packages = {row["name"]: row for row in _records_artifact(tmp_path)["packages"]}
    # two resolved base edges in app: Edge(Wire) and Confusable(Wire). The second
    # arrived with the fixture that pins a base never binding to a function-local
    # twin, and it is a real relation whichever Wire it resolves to -- so the
    # count moves with the fixture rather than the count being protected.
    assert packages["app"]["inheritance"] == 2
    assert packages["app"]["composition"] == 1


# ===========================================================================
# Claims held by their own rows. Each one names a claim that nothing else
# checks: a marker that must not match too loosely, a promise about counting
# the code must keep, a threshold a fixture must be able to red, a set that
# needs a pin, and a counter that needs a reader.
# ===========================================================================

def test_a_decorator_merely_mentioning_abstract_does_not_mark_a_class(tmp_path):
    """The marker is a NAME, not a substring of an expression. A decorator whose
    argument happens to contain the word -- `@register("abstract widgets")` --
    says nothing about whether the class can be instantiated.
    """
    rows = _by_name(_records_artifact(tmp_path))
    assert rows["Mentioner"]["abstract"] is False


def test_an_abstract_marker_is_still_recognised_by_its_terminal_name(tmp_path):
    """The control on the narrowing: the real marker must keep working, however
    it is imported or qualified.
    """
    rows = _by_name(_linked_artifact(tmp_path))
    assert rows["Refuser"]["abstract"] is True


def test_a_base_never_binds_to_a_function_local_class_of_the_same_name(tmp_path):
    """A module-level base name cannot refer to a class declared inside a
    function: no other module could import that twin, and the language would
    never resolve the base to it. Binding there would draw a confident wrong
    edge, so the same-file arm reaches module-level classes only and the import
    answers instead.
    """
    rows = _by_name(_records_artifact(tmp_path))
    resolved = rows["Confusable"]["bases_resolved"]
    assert [base["unit"] for base in resolved] == ["app/base.py"]


def test_a_shape_built_twice_and_never_read_is_refused(tmp_path):
    """The read floor's own case, and the one the suite lacked: reads are what
    make a shape an object rather than data being written. Without this, the
    floor could be deleted and every test still pass.
    """
    records = _records(_records_artifact(tmp_path))
    assert records  # records were admitted, so the refusal below means something
    assert ("alpha", "beta") not in records


def test_the_packages_block_holds_exactly_the_shaped_packages(tmp_path):
    """An exact set, not a membership check: a spurious row is as wrong as a
    missing one, and a test that only asks "is lonely present" cannot see one.
    """
    names = {row["name"] for row in _records_artifact(tmp_path)["packages"]}
    assert names == {"app", "lonely"}


def test_a_file_the_parser_refuses_is_counted_by_its_exception_class(tmp_path):
    """The counter is keyed by exception class so a broad catch cannot report
    a TypeError in the engine's own code as hostile input. This is its reader:
    a counter with none is how a canary dies quietly.
    """
    coverage = _records_artifact(tmp_path)["coverage"]
    assert coverage["blind"] == {"py_SyntaxError": 1}


def test_a_refused_file_is_counted_blind_and_never_also_shaped(tmp_path):
    """A unit cannot be both read and unreadable. The broken file must leave no
    package row of its own beyond the one its shaped neighbours earn, and the
    blind tally must be exactly one.
    """
    artifact = _records_artifact(tmp_path)
    assert sum(artifact["coverage"]["blind"].values()) == 1
    assert {row["name"] for row in artifact["packages"]} == {"app", "lonely"}


def test_the_walk_reaches_every_class_the_tree_holds(tmp_path):
    """A positive control on the walk itself: the count of class definitions
    the artifact reports must equal the count Python's own parser finds, so a
    walk that quietly stopped early cannot pass as a clean scan.
    """
    artifact = _artifact(tmp_path)
    from_tree = sum(1 for node in ast.walk(ast.parse(MODELS))
                    if isinstance(node, ast.ClassDef))
    assert len(artifact["objects"]) == from_tree == 3


# ===========================================================================
# What a subclass redefines, which base it redefines it from, and when the
# scan cannot know what it added. Its own fixture, so none of the tests above
# pays for a change here.
# ===========================================================================

SHAPES_PY = '''"""A base whose subclass redefines a field and a method."""


class Shape:
    """Declares a field and a method."""

    sides: int = 4

    def area(self):
        return 0.0


class Circle(Shape):
    """Reassigns the field, redefines the method, and adds a field."""

    sides = 0
    radius: float = 1.0

    def area(self):
        return 3.14 * self.radius ** 2
'''

ORDER_PY = '''"""A hierarchy whose method order is not breadth-first."""


class Root:
    """Declares the member the leaf redefines."""

    def render(self):
        return "root"


class Left(Root):
    """Declares nothing of its own."""


class Right:
    """Declares the same member, later in the language's method order."""

    def render(self):
        return "right"


class Leaf(Left, Right):
    """Redefines the member; the language reaches Root's before Right's."""

    def render(self):
        return "leaf"
'''

DIAMOND_PY = '''"""Two parents that share one root."""


class Origin:
    """The shared root, declaring the member."""

    def paint(self):
        return "origin"


class Near(Origin):
    """Declares nothing of its own."""


class Far(Origin):
    """Redeclares the member above the shared root."""

    def paint(self):
        return "far"


class Joined(Near, Far):
    """Redefines the member; the language reaches Far's before Origin's."""

    def paint(self):
        return "joined"
'''

TANGLED_PY = '''"""A hierarchy the language refuses: its two orders contradict."""


class First:
    """Declares the member, nearest by declaration."""

    def render(self):
        return "first"


class Second:
    """Declares the same member."""

    def render(self):
        return "second"


class Forward(First, Second):
    """Orders the two one way."""


class Backward(Second, First):
    """Orders the same two the other way."""


class Tangled(Forward, Backward):
    """Inherits both orders, so no method order exists for it."""

    def render(self):
        return "tangled"
'''

CUT_PY = '''"""Chains the scan can follow only part of the way."""
from outside_package import Outside


class Panel:
    """A base the run resolves."""

    def draw(self):
        return None


class Mid(Outside):
    """Its own base sits outside the scanned code."""

    def shared(self):
        return 1


class Low(Mid):
    """Defines a member of its own under a parent whose chain is cut."""

    def extra(self):
        return 3


class Event(Panel, Outside):
    """One base the run resolves and one outside the scanned code."""

    def fire(self):
        return True
'''


RING_PY = '''"""Two classes that each name the other as their base."""


class Ring(Loop):
    """Built on Loop, which is built on Ring."""

    def turn(self):
        return 1


class Loop(Ring):
    """Built on Ring, which is built on Loop."""

    def turn(self):
        return 2
'''


def _redefinitions_artifact(tmp_path):
    """Scan a repository of redefinitions, method orders and cut chains."""
    root = tmp_path / "repo"
    (root / "app").mkdir(parents=True)
    (root / "app" / "ring.py").write_text(RING_PY, encoding="utf-8")
    (root / "app" / "diamond.py").write_text(DIAMOND_PY, encoding="utf-8")
    (root / "app" / "shapes.py").write_text(SHAPES_PY, encoding="utf-8")
    (root / "app" / "order.py").write_text(ORDER_PY, encoding="utf-8")
    (root / "app" / "tangled.py").write_text(TANGLED_PY, encoding="utf-8")
    (root / "app" / "cut.py").write_text(CUT_PY, encoding="utf-8")
    cfg = ScanConfig()
    inventory = build_inventory(root, cfg)
    return objects.build_object_schema_artifact(
        root, inventory["manifest"], cfg, generated_at="2026-01-01T00:00:00Z")


def test_a_field_a_subclass_reassigns_is_an_override_named_under_the_key_field(tmp_path):
    """A subclass that reassigns a field its base declares has redefined that
    member, exactly as one that redefines a method has. Both entries carry the
    same keys, and the key naming the member says which kind it is.
    """
    rows = _by_name(_redefinitions_artifact(tmp_path))
    assert rows["Circle"]["overrides"] == [
        {"method": "area", "from": "Shape", "unit": "app/shapes.py"},
        {"field": "sides", "from": "Shape", "unit": "app/shapes.py"}]
    # a redefined member is neither kept nor added
    assert rows["Circle"]["inherits"] == []
    assert rows["Circle"]["adds"] == ["radius"]


def test_an_override_names_the_base_the_languages_own_method_order_reaches_first(tmp_path):
    """Python looks a member up depth-first through Left before it tries Right,
    so Leaf's render replaces Root's: Leaf, Left, Root, Right is the order the
    language itself computes for this class.
    """
    rows = _by_name(_redefinitions_artifact(tmp_path))
    assert rows["Leaf"]["overrides"] == [
        {"method": "render", "from": "Root", "unit": "app/order.py"}]


def test_two_parents_sharing_a_root_reach_the_root_last(tmp_path):
    """The language puts a shared root after every class built on it, so
    Joined's paint replaces Far's: Joined, Near, Far, Origin is the order
    Python computes, though Origin is reached through Near first.
    """
    rows = _by_name(_redefinitions_artifact(tmp_path))
    assert rows["Joined"]["overrides"] == [
        {"method": "paint", "from": "Far", "unit": "app/diamond.py"}]


def test_a_hierarchy_the_language_refuses_names_the_nearest_base_declaring_it(tmp_path):
    """No method order exists for Tangled, since its two parents order the same
    pair both ways. The scan still reads the file, and falls back to the
    nearest base by declaration that declares the member.
    """
    rows = _by_name(_redefinitions_artifact(tmp_path))
    assert rows["Tangled"]["overrides"] == [
        {"method": "render", "from": "First", "unit": "app/tangled.py"}]


def test_a_hierarchy_that_inherits_from_itself_still_scans_and_names_the_nearest_base(tmp_path):
    """The language refuses a class built on itself, but a repository can still
    say it, and one such file must never stop a whole scan. No method order
    exists for it, so its override names the nearest base by declaration.
    """
    rows = _by_name(_redefinitions_artifact(tmp_path))
    assert rows["Ring"]["overrides"] == [
        {"method": "turn", "from": "Loop", "unit": "app/ring.py"}]


def test_the_artifact_states_the_order_an_override_is_resolved_by(tmp_path):
    """Which base an override came from depends on a lookup order, so the order
    travels with the data like every other relation rule.
    """
    semantics = _redefinitions_artifact(tmp_path)["relation_semantics"]
    assert "overrides" in semantics
    assert semantics["overrides"].strip()


def test_a_class_under_a_parent_whose_chain_is_cut_carries_no_adds(tmp_path):
    """Mid's own base is outside the scanned code, so nothing measured whether
    that base declares Low's members. Calling them added would claim it did.
    """
    rows = _by_name(_redefinitions_artifact(tmp_path))
    assert "adds" not in rows["Low"]
    # what the resolved part of the chain proves is still stated
    assert rows["Low"]["inherits"] == ["shared"]
    assert rows["Low"]["overrides"] == []


def test_a_class_with_one_base_outside_the_scanned_code_carries_no_adds(tmp_path):
    rows = _by_name(_redefinitions_artifact(tmp_path))
    assert "adds" not in rows["Event"]
    assert rows["Event"]["inherits"] == ["draw"]


def test_a_class_whose_chain_resolves_whole_still_states_what_it_adds(tmp_path):
    """The control on the withholding: a chain the scan followed to its roots
    keeps its adds, so withholding them everywhere could not pass.
    """
    rows = _by_name(_redefinitions_artifact(tmp_path))
    assert rows["Circle"]["adds"] == ["radius"]
    assert rows["Leaf"]["adds"] == []


# ===========================================================================
# A class built on nothing. No base declares any of its members, so every
# member it defines is one it adds. Its own fixture, so none of the tests above
# pays for a change here.
# ===========================================================================

ROOTS_PY = '''"""Classes that name no base at all."""


class Palette:
    """Declares a field and a method, and is built on nothing."""

    depth: int = 8

    def blend(self):
        return None


class Marker:
    """Declares nothing at all."""
'''


def _roots_artifact(tmp_path):
    """Scan a repository whose classes name no base."""
    root = tmp_path / "repo"
    (root / "app").mkdir(parents=True)
    (root / "app" / "roots.py").write_text(ROOTS_PY, encoding="utf-8")
    cfg = ScanConfig()
    inventory = build_inventory(root, cfg)
    return objects.build_object_schema_artifact(
        root, inventory["manifest"], cfg, generated_at="2026-01-01T00:00:00Z")


def test_a_class_with_no_base_adds_every_member_it_defines(tmp_path):
    """No base declares any member of a class built on nothing, so the members
    it adds are all the members it defines. An empty list would say it adds
    nothing.
    """
    rows = _by_name(_roots_artifact(tmp_path))
    assert rows["Palette"]["adds"] == ["blend", "depth"]
    # nothing above it, so nothing is kept, redefined or refused
    assert rows["Palette"]["inherits"] == []
    assert rows["Palette"]["overrides"] == []


def test_a_class_with_no_base_and_no_members_adds_nothing(tmp_path):
    """The boundary: with no members to add, the empty list is the measured
    truth.
    """
    rows = _by_name(_roots_artifact(tmp_path))
    assert rows["Marker"]["adds"] == []


# ===========================================================================
# `object` written as a base. In Python 3 `class X(object):` and `class X:` are
# one class, so the scan answers them alike -- unless the file binds the name
# `object` itself, in which case the base is whatever the file bound.
# ===========================================================================

OBJECT_PY = '''"""The same class written twice: once on object, once on nothing."""


class ObjRoot(object):
    """Names object, the root every class already has."""

    size: int = 1

    def grow(self):
        return 2


class Bare:
    """Names nothing."""

    size: int = 1

    def grow(self):
        return 2


class Kid(ObjRoot):
    """Built on the class that names object."""

    def grow(self):
        return 3
'''

IMPORTED_OBJECT_PY = '''"""A file that imports a class under the name object."""
from elsewhere import object


class Shadowed(object):
    """Built on whatever this file imported as object."""

    def act(self):
        return 1
'''

ASSIGNED_OBJECT_PY = '''"""A file that assigns the name object at module level."""
from elsewhere import Base

object = Base


class Aliased(object):
    """Built on whatever this file assigned to object."""

    def act(self):
        return 1
'''

STARRED_OBJECT_PY = '''"""A file whose star import may bind any name, object included."""
from elsewhere import *


class Starred(object):
    """Built on object, or on whatever the star import brought in under it."""

    def act(self):
        return 1
'''

#: The keys that say how a class stands to its bases; ObjRoot and Bare must
#: agree on every one. Field and method entries carry their own lines, and
#: ObjRoot alone has a subclass, so those keys are left out of the comparison.
STANDING_KEYS = ("bases_resolved", "bases_unresolved", "depth", "inherits",
                 "overrides", "adds", "declines", "holds")


def _object_artifact(tmp_path):
    """Scan a repository that writes `object` as a base, plainly and rebound."""
    root = tmp_path / "repo"
    (root / "app").mkdir(parents=True)
    (root / "app" / "plain.py").write_text(OBJECT_PY, encoding="utf-8")
    (root / "app" / "imported.py").write_text(IMPORTED_OBJECT_PY, encoding="utf-8")
    (root / "app" / "assigned.py").write_text(ASSIGNED_OBJECT_PY, encoding="utf-8")
    (root / "app" / "starred.py").write_text(STARRED_OBJECT_PY, encoding="utf-8")
    cfg = ScanConfig()
    inventory = build_inventory(root, cfg)
    return objects.build_object_schema_artifact(
        root, inventory["manifest"], cfg, generated_at="2026-01-01T00:00:00Z")


def test_a_class_built_on_object_reads_like_one_built_on_nothing(tmp_path):
    """`class ObjRoot(object):` and `class Bare:` are one class in Python 3, so
    every key that says how each stands to its bases is the same -- `adds`
    included, present on both. The base is still recorded as written.
    """
    rows = _by_name(_object_artifact(tmp_path))
    for key in STANDING_KEYS:
        assert rows["ObjRoot"].get(key, "<absent>") == rows["Bare"].get(key, "<absent>"), key
    assert rows["ObjRoot"]["bases"] == ["object"]
    assert rows["ObjRoot"]["adds"] == ["grow", "size"]


def test_a_class_under_one_built_on_object_is_not_cut(tmp_path):
    """Kid's only parent names `object`, which hides no member, so the chain is
    whole: Kid states what it adds, and its redefinition names ObjRoot.
    """
    rows = _by_name(_object_artifact(tmp_path))
    assert rows["Kid"]["adds"] == []
    assert rows["Kid"]["overrides"] == [
        {"method": "grow", "from": "ObjRoot", "unit": "app/plain.py"}]


def test_a_file_that_imports_the_name_object_keeps_it_as_an_unresolved_base(tmp_path):
    """Here `object` is a class from outside the repository, not the root every
    class has, so it is named unresolved and nothing is said about what
    Shadowed adds.
    """
    rows = _by_name(_object_artifact(tmp_path))
    assert rows["Shadowed"]["bases_unresolved"] == ["object"]
    assert "adds" not in rows["Shadowed"]


def test_a_file_that_assigns_the_name_object_keeps_it_as_an_unresolved_base(tmp_path):
    rows = _by_name(_object_artifact(tmp_path))
    assert rows["Aliased"]["bases_unresolved"] == ["object"]
    assert "adds" not in rows["Aliased"]


def test_a_file_with_a_star_import_keeps_object_as_an_unresolved_base(tmp_path):
    """A star import may bring in a name `object`, and nothing the scan reads
    can say whether it did, so the base stays unresolved rather than guessed.
    """
    rows = _by_name(_object_artifact(tmp_path))
    assert rows["Starred"]["bases_unresolved"] == ["object"]
    assert "adds" not in rows["Starred"]


# ===========================================================================
# A class named after the class it is built on. While `class Echo(Echo):` runs,
# the name Echo still means what it meant before the statement: an imported
# class, or an earlier class of the same file -- never the class being defined.
# ===========================================================================

ECHO_PY = '''"""A class named after the outside class it is built on."""
from outside_library import Echo


class Echo(Echo):
    """Built on the imported Echo, never on itself."""

    def ring(self):
        return 1
'''

BELL_PY = '''"""A class redeclared on top of the earlier class of the same name."""


class Bell:
    """The first Bell."""

    def ring(self):
        return 0


class Bell(Bell):
    """Built on the first Bell, which is what the name meant before it."""

    def ring(self):
        return 1
'''


def _self_named_artifact(tmp_path):
    """Scan a repository whose classes are named after the class they are built on."""
    root = tmp_path / "repo"
    (root / "app").mkdir(parents=True)
    (root / "app" / "echo.py").write_text(ECHO_PY, encoding="utf-8")
    (root / "app" / "bell.py").write_text(BELL_PY, encoding="utf-8")
    cfg = ScanConfig()
    inventory = build_inventory(root, cfg)
    return objects.build_object_schema_artifact(
        root, inventory["manifest"], cfg, generated_at="2026-01-01T00:00:00Z")


def test_a_class_named_after_its_imported_base_is_built_on_the_outside_class_never_on_itself(tmp_path):
    """Echo's base is the Echo imported from outside the scanned code, so the
    base is unresolved and the chain is cut: no resolved base, no subclass of
    itself, nothing overridden from itself and no adds list.
    """
    rows = _by_name(_self_named_artifact(tmp_path))
    echo = rows["Echo"]
    assert echo["bases"] == ["Echo"]
    assert echo["bases_resolved"] == []
    assert echo["bases_unresolved"] == ["Echo"]
    assert echo["subclasses"] == []
    assert echo["overrides"] == []
    assert "adds" not in echo


def test_a_class_redeclaring_an_earlier_same_file_class_is_built_on_that_earlier_class(tmp_path):
    """The control on the self-reference rule: a same-file base that is a
    different, earlier class still resolves to it.
    """
    artifact = _self_named_artifact(tmp_path)
    first, second = [row for row in artifact["objects"] if row["name"] == "Bell"]
    assert first["def_line"] < second["def_line"]
    assert second["bases_resolved"] == [
        {"name": "Bell", "unit": "app/bell.py", "def_line": first["def_line"]}]
    assert second["overrides"] == [
        {"method": "ring", "from": "Bell", "unit": "app/bell.py"}]


# Three classes of one name in one file, each built on the one before: while the
# third `class Tri(Tri):` runs, the name Tri means the second class, the latest
# one the file has bound by then.
TRI_PY = '''"""Three classes of one name, each built on the one before."""


class Tri:
    def a(self):
        return 1


class Tri(Tri):
    def b(self):
        return 2


class Tri(Tri):
    def c(self):
        return 3
'''


def test_a_base_name_declared_twice_before_a_class_resolves_to_the_nearest_earlier_one(tmp_path):
    """The third Tri is built on the second, as Python binds the name, so it
    inherits what both earlier classes declare, a and b; the second is still
    built on the first, and no Tri is ever built on itself.
    """
    root = tmp_path / "repo"
    (root / "pkg").mkdir(parents=True)
    (root / "pkg" / "triple.py").write_text(TRI_PY, encoding="utf-8")
    cfg = ScanConfig()
    inventory = build_inventory(root, cfg)
    artifact = objects.build_object_schema_artifact(
        root, inventory["manifest"], cfg, generated_at="2026-01-01T00:00:00Z")
    first, second, third = [row for row in artifact["objects"] if row["name"] == "Tri"]
    assert first["def_line"] < second["def_line"] < third["def_line"], "premise: three Tri in order"
    assert first["bases_resolved"] == [], first
    assert second["bases_resolved"] == [
        {"name": "Tri", "unit": "pkg/triple.py", "def_line": first["def_line"]}], second
    assert third["bases_resolved"] == [
        {"name": "Tri", "unit": "pkg/triple.py", "def_line": second["def_line"]}], third
    assert third["inherits"] == ["a", "b"], third["inherits"]
    assert third["adds"] == ["c"], third.get("adds")
    for row in (first, second, third):
        # every resolved base's line, none of which may be the class's own
        lines = [base["def_line"] for base in row["bases_resolved"]]
        assert row["def_line"] not in lines, "a class is never built on itself: {!r}".format(row)
