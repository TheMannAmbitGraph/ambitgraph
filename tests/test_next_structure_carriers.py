"""The bridge from the scan's structure artifacts to the page's file nodes.

The pins cover the shapes carrier, the three absence states, and the three
refusal causes. Two names one level apart mean different things here and are
never interchanged -- `node.shapes` is the carrier the bridge publishes on a
payload node, while `artifact["shapes"]` is the row list the function-shape
artifact holds.

Every negative assertion carries a positive companion in the same test, so a
carrier that refuses everything is as red as one that attaches everything.
"""
import json
import subprocess
from pathlib import Path

from ambitgraph.config import ScanConfig
from ambitgraph.omniscient_next import build_data
from ambitgraph.pipeline import advance


#: The characters a drawn label may hold, as the shape artifact reports it.
TEXT_CAP = 45

#: This repository's root, which one pin scans instead of writing a fixture.
REPO_ROOT = Path(__file__).resolve().parents[1]


def _symbol(name, line, **extra):
    """One symbols row, in the shape the scan records for a definition.

    @param name: the definition's name (str)
    @param line: the line the scan recorded the definition on (int)
    @param extra: fields that replace or extend the defaults, such as `scope`,
        the scope identity the same-scope refusal keys on (dict)
    @return: the symbols row (dict)
    """
    return {"name": name, "kind": "function", "signature": "def %s" % name,
            "line": line, **extra}


def _shape(unit, name, def_line, **extra):
    """One function-shape row, in the shape the shape lane's producer emits.

    @param unit: the uid of the file the function was found in (str)
    @param name: the function's name (str)
    @param def_line: the line the shape lane recorded the definition on (int)
    @param extra: fields that replace or extend the defaults, such as
        `over_bound` for a function larger than the scan records (dict)
    @return: the shape row (dict)
    """
    row = {"unit": unit, "name": name, "def_line": def_line,
           "counts": {"statements": 1, "branches": 0, "loops": 0,
                      "exits": 1, "raises": 0, "depth": 1},
           "values": [], "calls": [], "recursive": False, "flow": []}
    row.update(extra)
    return row


def _object(unit, name, def_line, **extra):
    """One object row, in the shape the object lane's producer emits.

    @param unit: the uid of the file the class was declared in (str)
    @param name: the class's name (str)
    @param def_line: the line the object lane recorded the class on (int)
    @param extra: fields that replace or extend the defaults (dict)
    @return: the object row (dict)
    """
    row = {"unit": unit, "name": name, "def_line": def_line, "kind": "class",
           "bases": [], "decorators": [], "fields": [], "methods": []}
    row.update(extra)
    return row


def _write_run(tmp_path, files, shapes=None, objects=None, shaped=("py",),
               text_cap=TEXT_CAP, edges_coverage=None,
               name="run-structure", related=None):
    """Builds a run directory the page's data builder can read.

    Logic: writes the scan record, one symbols entry per file and an empty edge
    set, then the two structure artifacts the bridge reads -- the function shapes
    under their own top-level key and the object schema under its own. Both
    artifacts are written here rather than by the lanes that produce them, so
    these pins neither wait on those lanes nor assert on their files. Passing
    None for either artifact writes no such file at all, which is the state an
    older run, made by a scan without that lane, leaves behind.

    @param files: one (uid, lang, symbol rows) triple per file (sequence)
    @param shapes: the rows the function-shape artifact holds, or None to write
        no function-shape artifact (sequence or None)
    @param objects: the rows the object-schema artifact holds, or None to write
        no object-schema artifact (sequence or None)
    @param shaped: the languages both artifacts report as read (sequence of str)
    @param text_cap: the characters a drawn label may hold, as the shape lane
        reports having applied it (int)
    @param edges_coverage: the bounds the run traced under, which the function
        floor reads to decide which rows it could have traced at all, or None to
        write an edge set that states none (dict or None)
    @param name: the run directory's name (str)
    @param related: the languages the object schema reports relations measured
        for, or None to write no such key -- the shape of an older artifact
        written without that key (sequence of str or None)
    @return: the run directory's path
    """
    run = tmp_path / name
    (run / "results").mkdir(parents=True)
    (run / "scan.json").write_text('{"repo": "C:/x"}', encoding="utf-8")
    symbols = {"files": [{"uid": uid, "lines": 40, "lang": lang,
                          "symbols": list(rows)}
                         for uid, lang, rows in files]}
    (run / "results" / "symbols.json").write_text(
        json.dumps(symbols), encoding="utf-8")
    edges = {"engine": "test", "includes": [], "calls": [], "inbound": {}}
    if edges_coverage is not None:
        # the run's own record of what it traced under; the function floor reads
        # it to decide which rows it could have traced at all
        edges["coverage"] = dict(edges_coverage)
    (run / "results" / "edges.json").write_text(
        json.dumps(edges), encoding="utf-8")
    # every language the run saw, counted, beside the shorter list of the ones
    # a structure lane actually read -- the pair is what tells an unread
    # language apart from a file that held nothing
    present = {}
    for _uid, lang, _rows in files:
        present[lang] = present.get(lang, 0) + 1
    coverage = {"languages_present": present, "languages_shaped": list(shaped),
                "blind": {}}
    if shapes is not None:
        artifact = {"v": 1, "engine": "test",
                    "coverage": dict(coverage,
                                     bounds={"text_cap": text_cap}),
                    "shapes": list(shapes)}
        (run / "results" / "function_shapes.json").write_text(
            json.dumps(artifact), encoding="utf-8")
    if objects is not None:
        object_coverage = dict(coverage)
        if related is not None:
            object_coverage["languages_related"] = list(related)
        artifact = {"engine": "test", "coverage": object_coverage,
                    "objects": list(objects)}
        (run / "results" / "object_schema.json").write_text(
            json.dumps(artifact), encoding="utf-8")
    return run


def _node(data, uid):
    """The payload's file node for one uid.

    @param data: the payload the data builder returned (dict)
    @param uid: the file's uid (str)
    @return: the file node (dict)
    @raises AssertionError: when the payload carries no node for that uid
    """
    for node in data["nodes"]:
        if node["id"] == uid:
            return node
    raise AssertionError("the payload carries no node for %s" % uid)


def _state_of(node, field):
    """How one carrier stands on one node, as one of the three states.

    The three are named rather than compared as values, because an absent field
    and a present empty one are the two a reader most easily collapses: the
    first says the lane never read this file's language, the second says it was
    read and held nothing.

    @param node: the payload's file node (dict)
    @param field: the carrier's field name on that node (str)
    @return: "absent", "present-empty" or "present-populated" (str)
    """
    if field not in node:
        return "absent"
    return "present-empty" if not node[field] else "present-populated"


def test_a_python_files_node_carries_a_shape_for_every_function_the_scan_recorded(tmp_path):
    """Pin 1 -- every shape row the lane recorded for a file reaches that
    file's node, under its own key."""
    run = _write_run(
        tmp_path,
        [("app/service.py", "py", [_symbol("start", 10), _symbol("stop", 20)])],
        shapes=[_shape("app/service.py", "start", 10),
                _shape("app/service.py", "stop", 20)])

    node = _node(build_data(str(run)), "app/service.py")

    assert set(node["shapes"]) == {"10", "20"}
    assert node["shapes"]["10"]["name"] == "start"
    assert node["shapes"]["20"]["name"] == "stop"


def test_a_shape_is_keyed_by_its_definition_line_as_a_decimal_string(tmp_path):
    """Pin 2 -- the key is the decimal string of the line the TARGET's own rows
    carry, never an integer and never the artifact's own line.

    The key's type is read here, before anything serialises the payload, because
    an integer key would serialise to JSON as a string and pass a careless pin.
    """
    run = _write_run(
        tmp_path,
        [("app/service.py", "py", [_symbol("start", 138)])],
        shapes=[_shape("app/service.py", "start", 138)])

    node = _node(build_data(str(run)), "app/service.py")

    assert list(node["shapes"]) == ["138"]
    # the type itself, not the rendering of it
    assert all(isinstance(key, str) for key in node["shapes"])
    assert 138 not in node["shapes"]


def test_a_function_with_no_recorded_shape_has_no_key_rather_than_an_empty_one(tmp_path):
    """Pin 3 -- a function the shape lane never recorded is missing from the
    carrier entirely, while a function it recorded as too large to draw is
    present and says so."""
    run = _write_run(
        tmp_path,
        [("app/service.py", "py", [_symbol("drawn", 10),
                                   _symbol("too_big", 20),
                                   _symbol("never_shaped", 30)])],
        shapes=[_shape("app/service.py", "drawn", 10),
                _shape("app/service.py", "too_big", 20, over_bound=True,
                       flow=None)])

    shapes = _node(build_data(str(run)), "app/service.py")["shapes"]

    assert "10" in shapes
    assert shapes["20"]["over_bound"] is True
    assert "30" not in shapes


def test_a_file_in_a_language_the_lane_never_read_carries_no_shapes_field(tmp_path):
    """Pin 4 -- a file whose language no structure lane read carries no carrier
    at all, and the same run's read language still carries one.

    Both files ride in one run so the pin fails on a carrier that attaches
    nothing anywhere, which an assertion of absence alone would call correct.
    """
    run = _write_run(
        tmp_path,
        [("web/app.js", "js", [_symbol("render", 10)]),
         ("app/service.py", "py", [_symbol("start", 10)])],
        shapes=[_shape("app/service.py", "start", 10)],
        shaped=("py",))

    data = build_data(str(run))

    assert "shapes" not in _node(data, "web/app.js")
    assert _node(data, "app/service.py")["shapes"]


def test_a_python_file_with_no_functions_carries_an_empty_shapes_object_not_a_missing_one(tmp_path):
    """Pin 5 -- a file in a language the lane read, holding nothing to draw,
    carries an empty carrier, and the same run's populated file carries a full
    one."""
    run = _write_run(
        tmp_path,
        [("app/empty.py", "py", []),
         ("app/service.py", "py", [_symbol("start", 10)])],
        shapes=[_shape("app/service.py", "start", 10)])

    data = build_data(str(run))

    assert _node(data, "app/empty.py")["shapes"] == {}
    assert "shapes" in _node(data, "app/empty.py")
    assert _node(data, "app/service.py")["shapes"]


def test_the_three_absence_states_are_never_byte_identical(tmp_path):
    """Pin 6 -- the three states stay distinguishable on BOTH carriers at once.

    One assertion spans the shapes carrier and the objects carrier so a later
    simplification cannot collapse a state in one while the other still reads
    correctly. The states are compared as the three names a reader acts on, not
    as values, because the page says the first of them once per file and a
    reader told a measured nothing and an unmeasured nothing in the same words
    cannot tell which it was given.
    """
    run = _write_run(
        tmp_path,
        [("web/app.js", "js", [_symbol("render", 10)]),
         ("app/empty.py", "py", []),
         ("app/service.py", "py", [_symbol("start", 10)])],
        shapes=[_shape("app/service.py", "start", 10)],
        objects=[_object("app/service.py", "Service", 10)],
        shaped=("py",))

    data = build_data(str(run))
    states = {field: [_state_of(_node(data, uid), field)
                      for uid in ("web/app.js", "app/empty.py",
                                  "app/service.py")]
              for field in ("shapes", "objects")}

    assert states == {"shapes": ["absent", "present-empty",
                                 "present-populated"],
                      "objects": ["absent", "present-empty",
                                  "present-populated"]}


def test_a_shape_whose_line_disagrees_with_its_target_is_refused_while_an_agreeing_one_reaches_its_row(tmp_path):
    """Pin 15 -- both arms, because a carrier that refuses everything is as
    line-blind as one that attaches everything.

    The drift arm is the specimen the bridge's line check exists for: when the
    source has moved under the artifact, the name still matches while the lines
    no longer do. Attaching by name under the target's line there would paper
    over the drift, so the disagreement is refused and counted instead, and the
    page can say a measured nothing rather than show an empty drawing. The reach arm
    holds in the same file, so refusing everything cannot satisfy the pin.
    """
    run = _write_run(
        tmp_path,
        [("app/service.py", "py", [_symbol("agrees", 10),
                                   _symbol("drifted", 20)])],
        shapes=[_shape("app/service.py", "agrees", 10),
                # the source moved three lines under the artifact
                _shape("app/service.py", "drifted", 23)])

    node = _node(build_data(str(run)), "app/service.py")

    assert node["shapes"]["10"]["name"] == "agrees"
    assert "20" not in node["shapes"]
    assert "23" not in node["shapes"]
    assert node["shapes_refused"]["disagreement"] == 1


def test_a_name_defined_more_than_once_in_a_file_is_refused_rather_than_resolved(tmp_path):
    """Pin 15's same-name arm -- a name is not a key when its file declares it
    twice, so the carrier refuses both rather than picking one.

    The idiom behind the population is a definition made twice under a platform
    condition, where picking one draws the wrong platform's flowchart beside the
    right platform's code: wrong and plausible, which is worse than absent. The
    file's unambiguous function reaches its row in the same assertion, so the
    refusal is measurably narrower than refusing the file.
    """
    run = _write_run(
        tmp_path,
        [("app/portable.py", "py", [_symbol("lock", 10), _symbol("lock", 20),
                                    _symbol("unrelated", 30)])],
        shapes=[_shape("app/portable.py", "lock", 10),
                _shape("app/portable.py", "lock", 20),
                _shape("app/portable.py", "unrelated", 30)])

    node = _node(build_data(str(run)), "app/portable.py")

    assert "10" not in node["shapes"]
    assert "20" not in node["shapes"]
    assert node["shapes"]["30"]["name"] == "unrelated"
    assert node["shapes_refused"]["same_name"] == 2


def test_a_shape_matching_no_function_is_refused_rather_than_silently_attached(tmp_path):
    """Pin 16 -- a shape row naming a function the file does not hold is
    refused and counted, never attached under its own line.

    Silent non-attachment is the failure this arm exists to prevent: a correct
    page, an absent feature, and nothing red anywhere. The file's real function
    reaches its row in the same assertion.
    """
    run = _write_run(
        tmp_path,
        [("app/service.py", "py", [_symbol("start", 10)])],
        shapes=[_shape("app/service.py", "start", 10),
                _shape("app/service.py", "ghost", 99)])

    node = _node(build_data(str(run)), "app/service.py")

    assert node["shapes"]["10"]["name"] == "start"
    assert "99" not in node["shapes"]
    assert node["shapes_refused"]["orphan"] == 1


def test_the_text_cap_reaches_the_page_so_it_can_say_which_cut_was_the_engines(tmp_path):
    """Pin 7 -- the cap the shape lane applied arrives on the payload, so the
    page can say which of two cuts in series was the engine's.

    The fixture states a cap that is not the lane's own default, so a payload
    carrying a constant instead of the artifact's measurement fails here.
    """
    run = _write_run(
        tmp_path,
        [("app/service.py", "py", [_symbol("start", 10)])],
        shapes=[_shape("app/service.py", "start", 10)],
        text_cap=31)

    assert build_data(str(run))["text_cap"] == 31


def test_a_files_node_carries_its_classes_in_the_order_they_are_declared(tmp_path):
    """Pin 8 -- declaration order reaches the page, because that order decides
    which parent's method wins and a drawing must not hide it.

    The two classes are declared in an order no sort would reproduce, so a
    carrier that sorted by name or by anything else fails here.
    """
    run = _write_run(
        tmp_path,
        [("app/models.py", "py", [_symbol("Zebra", 10), _symbol("Alpha", 20)])],
        objects=[_object("app/models.py", "Zebra", 10),
                 _object("app/models.py", "Alpha", 20)])

    node = _node(build_data(str(run)), "app/models.py")

    assert [row["name"] for row in node["objects"]] == ["Zebra", "Alpha"]


def test_an_inferred_record_rides_beside_a_declared_class(tmp_path):
    """Pin 9 -- both kinds of object reach the page, since a shape the code
    only ever builds and reads is as real to a reader as a declared class."""
    run = _write_run(
        tmp_path,
        [("app/models.py", "py", [_symbol("Declared", 10)])],
        objects=[_object("app/models.py", "Declared", 10),
                 _object("app/models.py", "Inferred", 20, kind="record",
                         declared=False)])

    node = _node(build_data(str(run)), "app/models.py")

    assert [row["kind"] for row in node["objects"]] == ["class", "record"]


def test_a_files_measured_relation_counts_ride_with_its_objects(tmp_path):
    """Pin 10 -- the page's zero sentence is a measurement.

    A file the lane shaped carries its relation counts even when they are zero,
    because counting rows on a page cannot tell a file with no inheritance from
    a file nobody read. Both files ride in one run, so a carrier that omits the
    zero fails here rather than looking correct on the populated one.
    """
    run = _write_run(
        tmp_path,
        [("app/tree.py", "py", [_symbol("Child", 10)]),
         ("app/flat.py", "py", [_symbol("Lonely", 10)])],
        objects=[_object("app/tree.py", "Child", 10,
                         bases_resolved=[{"class": "Parent"},
                                         {"class": "Mixin"}],
                         holds=[{"field": "owner"}]),
                 _object("app/flat.py", "Lonely", 10)])

    data = build_data(str(run))

    assert _node(data, "app/tree.py")["objects_relations"] == {
        "inheritance": 2, "composition": 1}
    assert _node(data, "app/flat.py")["objects_relations"] == {
        "inheritance": 0, "composition": 0}


def test_a_file_the_object_lane_never_shaped_carries_no_objects_field(tmp_path):
    """Pin 11 -- absent is not false, and the same run's shaped file still
    carries its objects."""
    run = _write_run(
        tmp_path,
        [("web/app.js", "js", [_symbol("Widget", 10)]),
         ("app/models.py", "py", [_symbol("Model", 10)])],
        objects=[_object("app/models.py", "Model", 10)],
        shaped=("py",))

    data = build_data(str(run))

    assert "objects" not in _node(data, "web/app.js")
    assert _node(data, "app/models.py")["objects"]


def test_a_file_whose_relations_were_never_measured_carries_its_objects_but_no_relation_counts(tmp_path):
    """A relation count nobody measured is never printed as a zero.

    The object lane read both files' members, and measured relations for Python
    only. The TypeScript file carries its objects and no relation counts at all;
    the Python file beside it carries both.
    """
    run = _write_run(
        tmp_path,
        [("web/app.ts", "js", [_symbol("Widget", 10)]),
         ("app/models.py", "py", [_symbol("Model", 10)])],
        objects=[_object("web/app.ts", "Widget", 10, kind="interface"),
                 _object("app/models.py", "Model", 10, bases_resolved=[],
                         holds=[])],
        shaped=("js", "py"), related=("py",))

    data = build_data(str(run))

    script = _node(data, "web/app.ts")
    assert script["objects"] and "objects_relations" not in script
    model = _node(data, "app/models.py")
    assert model["objects"]
    assert model["objects_relations"] == {"inheritance": 0, "composition": 0}


def test_an_object_schema_written_before_relations_were_declared_still_counts_them(tmp_path):
    """An artifact with no languages_related key is one whose every
    shaped language had its relations measured, which is what such an
    artifact means."""
    run = _write_run(
        tmp_path,
        [("app/models.py", "py", [_symbol("Model", 10)])],
        objects=[_object("app/models.py", "Model", 10, bases_resolved=[],
                         holds=[])],
        shaped=("py",))

    data = build_data(str(run))

    assert _node(data, "app/models.py")["objects_relations"] == {
        "inheritance": 0, "composition": 0}


def test_an_absent_object_artifact_leaves_every_node_without_an_objects_field(tmp_path):
    """Pin 12 -- the whole object artifact missing reads as every file unshaped,
    never as every file empty.

    The shapes carrier is populated in the same run, so a payload that attached
    nothing at all would fail here rather than pass by emptiness.
    """
    run = _write_run(
        tmp_path,
        [("app/service.py", "py", [_symbol("start", 10)])],
        shapes=[_shape("app/service.py", "start", 10)],
        objects=None)

    node = _node(build_data(str(run)), "app/service.py")

    assert "objects" not in node
    assert "objects_relations" not in node
    assert node["shapes"]


def test_an_older_run_without_the_shapes_artifact_still_builds_a_payload(tmp_path):
    """Pin 13 -- an older run with no function-shape artifact still builds a
    page, and the artifact's absence is not an error anywhere.

    The objects carrier rides in the same run, so a payload that failed to build
    either carrier would fail here rather than pass on the missing one.
    """
    run = _write_run(
        tmp_path,
        [("app/service.py", "py", [_symbol("start", 10)])],
        shapes=None,
        objects=[_object("app/service.py", "Service", 10)])

    node = _node(build_data(str(run)), "app/service.py")

    assert "shapes" not in node
    assert "shapes_refused" not in node
    assert node["objects"]


def test_the_payload_carries_no_shape_for_a_file_the_manifest_does_not_hold(tmp_path):
    """Pin 14 -- no orphan keys: a row naming a file the run never listed
    reaches no node, and the listed file's own carrier is untouched by it."""
    run = _write_run(
        tmp_path,
        [("app/service.py", "py", [_symbol("start", 10)])],
        shapes=[_shape("app/service.py", "start", 10),
                _shape("app/vanished.py", "gone", 10)])

    data = build_data(str(run))

    assert [node["id"] for node in data["nodes"]] == ["app/service.py"]
    assert set(_node(data, "app/service.py")["shapes"]) == {"10"}


def test_two_definitions_sharing_one_line_are_refused_rather_than_one_kept(tmp_path):
    """Two definitions on one physical line resolve to distinct (name, line)
    pairs but to ONE decimal attachment key, so publishing both would keep
    whichever was written last and lose the other with no error anywhere.

    Both are refused and the refusal is counted, because keeping one means the
    page draws a picture of one function under a key the reader will read as
    the other's. The file's unshared definition reaches its row in the same
    assertion, so refusing the whole file fails here.
    """
    run = _write_run(
        tmp_path,
        [("app/pair.py", "py", [_symbol("first", 10),
                                _symbol("second", 10),
                                _symbol("alone", 20)])],
        shapes=[_shape("app/pair.py", "first", 10),
                _shape("app/pair.py", "second", 10),
                _shape("app/pair.py", "alone", 20)])

    node = _node(build_data(str(run)), "app/pair.py")

    assert "10" not in node["shapes"]
    assert node["shapes"]["20"]["name"] == "alone"
    assert node["shapes_refused"]["one_line"] == 2


def test_a_same_scope_twin_is_refused_while_a_cross_class_share_reaches(tmp_path):
    """The twin predicate, in all three of its cases at once.

    A name its file binds twice IN ONE SCOPE is refused: the platform-conditional
    idiom, where picking one twin draws the wrong platform's flowchart beside the
    right platform's code. A name two different classes each bind once is NOT a
    collision and reaches its row -- the carve-out, whose highest-mass member is
    `__init__`. A name bound twice inside ONE class body is refused for the same
    reason as the module-level twins, and it is the case that rules out carving
    out methods wholesale.

    All three ride one file, so a carrier that refuses everything fails on the
    cross-class share and a carrier that resolves everything fails on both twins.

    WHY THE REFUSAL IS NOT REDUNDANT WITH THE PAIR, stated because a later
    reader will otherwise delete it as dead weight: the (name, line) pair does
    resolve twins correctly whenever the two artifacts agree about the lines, so
    the arm looks superfluous. It is not. Take two bindings of one name at lines
    10 and 20, and a shape artifact whose lines have drifted forward: a shape
    carrying line 20 pairs with the DEFINITION at line 20 and attaches, while
    the shape it actually describes is the one at line 10. The corroboration
    SUCCEEDS, so no drift is detected and no refusal is recorded -- the page
    draws one definition's flowchart under the other's line, silently. A name
    bound once cannot fail this way, because a drifted shape for a unique name
    lands on no definition of that name. The refusal exists for exactly the case
    where corroboration can succeed against the wrong twin.
    """
    run = _write_run(
        tmp_path,
        [("app/mixed.py", "py", [
            # two module-level bindings of one name, on different lines
            _symbol("lock", 10, scope=""),
            _symbol("lock", 20, scope=""),
            # one binding each in two different classes
            _symbol("__init__", 30, scope="Foo"),
            _symbol("__init__", 40, scope="Bar"),
            # two bindings of one name inside ONE class body
            _symbol("handle", 50, scope="Baz"),
            _symbol("handle", 60, scope="Baz"),
        ])],
        shapes=[_shape("app/mixed.py", name, line) for name, line in
                (("lock", 10), ("lock", 20), ("__init__", 30),
                 ("__init__", 40), ("handle", 50), ("handle", 60))])

    node = _node(build_data(str(run)), "app/mixed.py")

    # the module-level twins and the same-class twins refuse
    for line in ("10", "20", "50", "60"):
        assert line not in node["shapes"]
    # the cross-class share is not a collision and reaches both rows
    assert node["shapes"]["30"]["name"] == "__init__"
    assert node["shapes"]["40"]["name"] == "__init__"
    assert node["shapes_refused"]["same_name"] == 4


def test_the_carrier_refuses_a_twin_the_page_never_grouped(tmp_path):
    """The parity pin: the refusal is decided from the file's own definitions,
    never from the page's same-name grouping.

    The page groups same-named rows only among those the scan traced, so a name
    bound twice where one binding is too short to trace reaches the page with NO
    grouping at all. The carrier must refuse it anyway, because the ambiguity is
    a fact about the file and not about what the scan managed to trace.

    This specimen is the one that separates a resolver reading the file from a
    resolver reading the page: the second would see no grouping here, resolve
    the name, and attach a drawing to an ambiguous definition -- the failure the
    refusal exists to prevent, arrived at by trusting a presentation.

    GREEN BY DESIGN, deliberately, and this is the whole of what it claims:
    A LATER REFACTOR THAT KEYS THE REFUSAL OFF THE PAGE'S GROUPING REDS HERE.

    It claims nothing about the code beyond that, because the carrier cannot
    consult the grouping at all: it is never handed it. The attachment
    runs while the node is being built and the floor groups afterwards, so the
    property holds structurally rather than by anything this pin checks. The
    fixture is what makes the claim testable -- an UNTRACED twin is the one
    specimen where the file and the page disagree, so a resolver rebuilt to read
    the grouping passes every other pin in this module and fails only this one.

    A pin that goes red only when the design changes is the weaker kind, and
    saying so is part of the claim: it is not evidence that the refusal is
    correct, only a guard that it cannot be rewired wrongly later.
    """
    run = _write_run(
        tmp_path,
        [("app/short.py", "py", [
            # two bindings of one name in one scope, both too short to trace
            _symbol("ab", 10, scope=""),
            _symbol("ab", 20, scope=""),
            # a traced, unambiguous definition, so refusing the file fails here
            _symbol("handle", 30, scope=""),
        ])],
        shapes=[_shape("app/short.py", "ab", 10),
                _shape("app/short.py", "ab", 20),
                _shape("app/short.py", "handle", 30)],
        # the bound the run traced under: a two-character name was never traced
        edges_coverage={"call_name_min_length": 3})

    node = _node(build_data(str(run)), "app/short.py")

    # the page grouped nothing, because neither twin was ever traced
    grouped = [row for row in node["fns"] if "same_name_lines" in row]
    assert grouped == [], "the fixture no longer produces an ungrouped twin"
    # and the carrier refused them regardless, from the file's own definitions
    assert "10" not in node["shapes"]
    assert "20" not in node["shapes"]
    assert node["shapes_refused"]["same_name"] == 2
    # the unambiguous definition still reaches its row
    assert node["shapes"]["30"]["name"] == "handle"


def _scan_this_repository(tmp_path):
    """Scan the repository this file lives in, through the shipped scan path.

    No fixture writes the tree: the population is the repository's own, which is
    the whole point of the one pin that uses this. The entry is the same
    `advance` the product runs, pointed at the repository root, so a pin built on
    it measures the shipped path rather than a model of it.

    @param tmp_path: the directory the run is written under (Path)
    @return: the run directory, holding every artifact the scan emits (Path)
    """
    out = tmp_path / "scan-this-repository"
    advance(REPO_ROOT, ScanConfig(), out)
    return out


def _tree_sha():
    """The commit this repository is checked out at.

    A population counted on a live tree is a measurement OF that tree, so the
    assertions report the sha they were taken at rather than a bare number. A
    tree with no readable sha says so instead of guessing one.

    @return: the checked-out commit, or a stated reason it is unknown (str)
    """
    try:
        done = subprocess.run(["git", "-C", str(REPO_ROOT), "rev-parse", "HEAD"],
                              capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.SubprocessError):
        return "unreadable (git did not answer)"
    return done.stdout.strip() or "unreadable (no sha printed)"


def _scopes_by_definition(run):
    """Each definition's scope identity, keyed by the file and name it was
    recorded under.

    Read from the run's own symbols artifact rather than recomputed, because the
    scope the carrier refused on is the one the scan wrote, and a second walk
    here would be a different reading wearing the same name.

    @param run: the run directory (Path)
    @return: (file uid, definition name) -> the scope identities recorded for it
        (dict of tuple to set of str)
    """
    text = (run / "results" / "symbols.json").read_text(encoding="utf-8")
    scopes = {}
    for entry in json.loads(text)["files"]:
        for row in entry.get("symbols") or ():
            if isinstance(row, dict) and "name" in row:
                key = (entry["uid"], row["name"])
                scopes.setdefault(key, set()).add(row.get("scope") or "")
    return scopes


def test_a_method_and_a_nested_definition_reach_the_page_on_this_repository(
        tmp_path):
    """The bridge's only pin whose population is the repository's own.

    Every other pin here drives a fixture, which proves the carrier and never
    proves that a shape reaches a real node. Two needs meet in this one: the
    function floor runs its own population guard on this repository rather than
    on a fixture, and the member population is measured where the rows land on
    the page's nodes rather than where they are assembled.

    WHAT EACH ASSERTION ACTUALLY PROVES, because the obvious spelling of this pin
    proves less than it looks like. A module-level function reaching the page
    proves nothing about members: a reader that sees module scope alone puts it
    there too. So the two named populations here are read from the scan's own
    scope field, which is empty exactly for a module-level binding:

      * `__init__` drawn with a NON-EMPTY scope is a method on the page.
      * a definition drawn with a DOTTED scope sits inside another definition
        that itself sits inside one, which is a depth no module-scope reader
        could report at all.

    THOSE TWO PROVE THE SUBSTRATE AND NOTHING MORE, which is measured rather
    than assumed: under a file-wide rule they stay GREEN. A name bound once in a
    file is not refused by that rule either, and a file holding exactly one
    class's `__init__` is the common case, so "at least one member reached the
    page" survives the wrong rule intact. Those two assertions are therefore not
    the carve-out working on a real tree: mutating the rule to file-wide leaves
    them green.

      * SO THE THIRD ASSERTION IS THE ONE THAT DISCRIMINATES: a name bound in TWO
        OR MORE DIFFERENT SCOPES inside one file reaches the page more than once.
        That is the carve-out itself, on this repository's own code -- the
        file-wide rule refuses every binding of such a name, so this assertion is
        what notices the rule becoming file-wide. The population is read from the run's
        own rows rather than named here, because a hardcoded file is a pin on a
        file rather than on a rule.

    Every count is reported with the tree's sha, since a population counted on a
    live tree is a measurement of that tree and not a constant.
    """
    run = _scan_this_repository(tmp_path)
    data = build_data(str(run))
    at = "at tree %s" % _tree_sha()

    nodes_with_shapes = [node for node in data["nodes"] if node.get("shapes")]
    assert nodes_with_shapes, "no node on this repository carries a shape, %s" % at

    scopes = _scopes_by_definition(run)
    drawn_methods, drawn_nested = [], []
    for node in nodes_with_shapes:
        for row in node["shapes"].values():
            for scope in scopes.get((node["id"], row["name"]), ()):
                if not scope:
                    continue
                if row["name"] == "__init__":
                    drawn_methods.append((node["id"], scope))
                if "." in scope:
                    drawn_nested.append((node["id"], row["name"], scope))

    assert drawn_methods, (
        "no `__init__` reached the page carrying a scope, %s -- %d nodes carry "
        "shapes, so the carrier runs and the members are what is missing"
        % (at, len(nodes_with_shapes)))
    assert drawn_nested, (
        "no definition reached the page with a dotted scope, %s -- %d nodes "
        "carry shapes and %d methods were drawn"
        % (at, len(nodes_with_shapes), len(drawn_methods)))

    # the carve-out, on this repository's own code and not on a fixture: a name
    # bound in two or more DIFFERENT scopes within one file is not a collision,
    # so more than one of its bindings reaches the page. The file-wide rule
    # refuses every binding of such a name, which is why this is the assertion
    # that notices a file-wide rule
    nodes_by_uid = {node["id"]: node for node in nodes_with_shapes}
    cross_scope_names = {key: sorted(found) for key, found in scopes.items()
                         if len(found) >= 2}
    carved = {}
    for (uid, name), scope_list in cross_scope_names.items():
        node = nodes_by_uid.get(uid)
        if node is None:
            continue
        drawn = [row for row in node["shapes"].values() if row["name"] == name]
        if len(drawn) >= 2:
            carved[(uid, name)] = scope_list
    assert carved, (
        "no name bound in two or more different scopes within one file reached "
        "the page more than once, %s -- the run's own rows hold %d such names, "
        "so the population exists and the carve-out is what is missing"
        % (at, len(cross_scope_names)))
