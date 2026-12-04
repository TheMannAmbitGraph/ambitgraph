"""The door-list gate schema's fixture
set -- a table of all sixteen multi-door units,
plus four named refinement shapes, plus the negatives this schema
itself calls out. Every fixture below is authored fresh, from the SHAPE
each access check takes -- never copied from a scanned tree (the same
discipline test_symbols_negref.py's own docstring states) -- and every
acceptance-level test routes through the REAL loader (build_inventory +
symbols.build_file_plane), the path a real scan takes.
"""
from ambitgraph.config import ScanConfig
from ambitgraph.inventory import build_inventory
from ambitgraph import symbols as sym


def _plane(root, cfg=None):
    cfg = cfg or ScanConfig()
    inv = build_inventory(root, cfg)
    return sym.build_file_plane(root, inv["manifest"], cfg)


def _by_uid(plane):
    return {f["uid"]: f for f in plane["files"]}


# The base-credential vocabulary (bearer / keycard /
# admin-session / session / owner / public) plus the qualifier vocabulary
# (+post / +origin / +csrf / +inPod(scope)) and the
# include-derived door list. The call names are the fixtures' own
# (isGatekept, bearerKeyMatches, refererIsLocal, guardForm, inPod, and
# isAdminSession for flatten-*'s base) -- only the shape of each
# check matters, never the function's name.
_DOOR_CFG = ScanConfig(
    access_gates=[
        {"label": "keycard", "negated_call": "isGatekept"},
        {"label": "bearer", "negated_call": "bearerKeyMatches"},
        {"label": "admin-session", "negated_call": "isAdminSession"},
    ],
    qualifiers=[
        # DECLARATION order
        # IS canonical order -- post before origin/csrf, matching every
        # expected door string's own spelling ("keycard+post+origin+csrf").
        {"tag": "post", "method_equals": "POST"},
        {"tag": "origin", "call": "refererIsLocal("},
        {"tag": "csrf", "call": "guardForm("},
        {"tag": "inPod", "call": "inPod(", "capture_scope": True},
    ],
    include_gates=[
        {"include": "kit/front-gate.jspf",
         "doors": ["bearer", "keycard"],
         "refinements": ["write-side guard: POST/PUT/DELETE/PATCH "
                         "additionally require CSRF-or-same-origin"]},
    ],
)


def _row(tmp_path, filename: str, body: str):
    root = tmp_path / "repo"
    root.mkdir(exist_ok=True)
    (root / filename).write_text(body, encoding="utf-8")
    return _by_uid(_plane(root, _DOOR_CFG))[filename]


# ===========================================================================
# The [bearer, keycard] quartet:
# quartet-one.jsp / quartet-two.jsp / quartet-three.jsp / index.jsp.
# One shared shape, asserted against all four names.
# ===========================================================================

_QUARTET_BODY = (
    '<%\n'
    '    if (!bearerKeyMatches(request) && !isGatekept(session)) {\n'
    '        response.sendError(403, "this page needs a key or a keycard sign-in");\n'
    '        return;\n'
    '    }\n'
    '%>\n')


def test_quartet_first_unit(tmp_path):
    row = _row(tmp_path, "quartet-one.jsp", _QUARTET_BODY)
    assert row["access_doors"] == ["bearer", "keycard"]
    assert row["access_gate"] == "bearer"


def test_quartet_second_unit(tmp_path):
    row = _row(tmp_path, "quartet-two.jsp", _QUARTET_BODY)
    assert row["access_doors"] == ["bearer", "keycard"]


def test_quartet_third_unit(tmp_path):
    row = _row(tmp_path, "quartet-three.jsp", _QUARTET_BODY)
    assert row["access_doors"] == ["bearer", "keycard"]


def test_quartet_index_page(tmp_path):
    row = _row(tmp_path, "index.jsp", _QUARTET_BODY)
    assert row["access_doors"] == ["bearer", "keycard"]


# ===========================================================================
# WEB-INF/kit/front-gate.jspf's own gate ([bearer,
# keycard] + a write-guard refinement) is INHERITED by its includers
# via the include_gates config, not decomposed from front-gate.jspf's
# own condition (that file is itself "internal" -- never HTTP-reachable).
# ===========================================================================

def test_include_derived_doors_and_write_guard_refinement(tmp_path):
    row = _row(tmp_path, "some-page.jsp",
              '<%@ include file="/WEB-INF/kit/front-gate.jspf" %>\n'
              '<%! %>\n')
    assert row["access_doors"] == ["bearer", "keycard"]
    assert row["access_gate"] == "bearer"
    assert row["access_refinements"] == [
        "write-side guard: POST/PUT/DELETE/PATCH additionally require "
        "CSRF-or-same-origin"]


# ===========================================================================
# The eight-unit [bearer, keycard+origin+csrf] family
# (eight-a.jsp and seven siblings).
# ===========================================================================

_EIGHT_FAMILY_BODY = (
    '<%\n'
    '    if (!bearerKeyMatches(request)\n'
    '            && !(isGatekept(session) && refererIsLocal(request)\n'
    '                 && guardForm(request, response))) {\n'
    '        response.sendError(403);\n'
    '        return;\n'
    '    }\n'
    '%>\n')


def test_eight_family_unit_a(tmp_path):
    row = _row(tmp_path, "eight-a.jsp", _EIGHT_FAMILY_BODY)
    assert row["access_doors"] == ["bearer", "keycard+origin+csrf"]
    assert row["access_gate"] == "bearer"


def test_eight_family_unit_b(tmp_path):
    row = _row(tmp_path, "eight-b.jsp", _EIGHT_FAMILY_BODY)
    assert row["access_doors"] == ["bearer", "keycard+origin+csrf"]


def test_eight_family_unit_c(tmp_path):
    row = _row(tmp_path, "eight-c.jsp", _EIGHT_FAMILY_BODY)
    assert row["access_doors"] == ["bearer", "keycard+origin+csrf"]


def test_eight_family_unit_d(tmp_path):
    row = _row(tmp_path, "eight-d.jsp", _EIGHT_FAMILY_BODY)
    assert row["access_doors"] == ["bearer", "keycard+origin+csrf"]


def test_eight_family_unit_e(tmp_path):
    row = _row(tmp_path, "eight-e.jsp", _EIGHT_FAMILY_BODY)
    assert row["access_doors"] == ["bearer", "keycard+origin+csrf"]


def test_eight_family_unit_f(tmp_path):
    row = _row(tmp_path, "eight-f.jsp", _EIGHT_FAMILY_BODY)
    assert row["access_doors"] == ["bearer", "keycard+origin+csrf"]


def test_eight_family_unit_g(tmp_path):
    row = _row(tmp_path, "eight-g.jsp", _EIGHT_FAMILY_BODY)
    assert row["access_doors"] == ["bearer", "keycard+origin+csrf"]


def test_eight_family_unit_h(tmp_path):
    row = _row(tmp_path, "eight-h.jsp", _EIGHT_FAMILY_BODY)
    assert row["access_doors"] == ["bearer", "keycard+origin+csrf"]


# ===========================================================================
# post-qualified.jsp's own extra +post qualifier:
# [bearer, keycard+post+origin+csrf].
# ===========================================================================

def test_extra_post_qualifier_joins_the_second_door(tmp_path):
    row = _row(tmp_path, "post-qualified.jsp", (
        '<%\n'
        '    if (!bearerKeyMatches(request)\n'
        '            && !(isGatekept(session) && guardForm(feedForm)\n'
        '                 && request.getMethod().equals("POST") && refererIsLocal(request))) {\n'
        '        response.setStatus(403);\n'
        '        feedPullLog.refusedPull();\n'
        '        return;\n'
        '    }\n'
        '%>\n'))
    assert row["access_doors"] == ["bearer", "keycard+post+origin+csrf"]


# ===========================================================================
# The two three-door units (flatten-*: "the list is
# semantic, not a transcription"). admin-session is a
# COMPARISON (`session.getAttribute("panelAccessId") != null`), never a
# callable `isAdminSession(session)` stand-in (the substituted-callable
# discipline this whole suite is bound by). A comparison can NEVER be
# recognized by _match_base_call_in_term (calls only) -- the honest result
# is TWO classified doors [bearer, keycard+origin+csrf] PLUS
# doors_partial:true and a refinement naming the comparison verbatim,
# exactly the expected result for
# flatten-a.jsp / flatten-b.jsp.
# ===========================================================================

_FLATTEN_BODY = (
    '<%\n'
    '    if (!bearerKeyMatches(request)\n'
    '            && !((session.getAttribute("panelAccessId") != null\n'
    '                  || isGatekept(session))\n'
    '                 && refererIsLocal(request) && guardForm(request, response))) {\n'
    '        response.sendError(403);\n'
    '        return;\n'
    '    }\n'
    '%>\n')


def test_flatten_first_unit(tmp_path):
    row = _row(tmp_path, "flatten-a.jsp", _FLATTEN_BODY)
    assert row["access_doors"] == ["bearer", "keycard+origin+csrf"]
    assert row["access_gate"] == "bearer"
    assert row["doors_partial"] is True
    assert len(row["access_refinements"]) == 1
    assert 'session.getAttribute("panelAccessId") != null' in row["access_refinements"][0]
    assert "could not classify as a door" in row["access_refinements"][0]


def test_flatten_second_unit(tmp_path):
    row = _row(tmp_path, "flatten-b.jsp", _FLATTEN_BODY)
    assert row["access_doors"] == ["bearer", "keycard+origin+csrf"]
    assert row["doors_partial"] is True


# ===========================================================================
# The inverted pair, order preserved:
# [keycard+post+origin, bearer] (inverted-a.jsp's trap --
# a boolean-assignment door 1, and a LATER positive fallback check naming
# door 2, only reached if door 1 fails).
# ===========================================================================

_INVERTED_PAIR_BODY = (
    '<%\n'
    '    boolean copyAllowed = request.getMethod().equals("POST")\n'
    '              && isGatekept(session) && refererIsLocal(request);\n'
    '    if (!copyAllowed) {\n'
    '        if (bearerKeyMatches(request)) { copyAllowed = true; }\n'
    '        if (!copyAllowed) {\n'
    '            response.sendError(404, "no copy job at this address");\n'
    '            return;\n'
    '        }\n'
    '    }\n'
    '%>\n')


def test_inverted_pair_first_unit(tmp_path):
    row = _row(tmp_path, "inverted-a.jsp", _INVERTED_PAIR_BODY)
    assert row["access_doors"] == ["keycard+post+origin", "bearer"]
    assert row["access_gate"] == "keycard"


def test_inverted_pair_second_unit(tmp_path):
    row = _row(tmp_path, "inverted-b.jsp", _INVERTED_PAIR_BODY)
    assert row["access_doors"] == ["keycard+post+origin", "bearer"]


# ===========================================================================
# The sixteenth two-door unit:
# nested-recheck.jsp -- [bearer, keycard+inPod(gardens)],
# PLUS its own in-page write-door refinement (a narrower, nested
# negated-refusal check behind the entry gate -- never a new door).
# The unit's
# source shape -- the inPod call takes 3 arguments (session, request,
# "gardens"), never a 2-arg `inPod(session, "garden")` stand-in.
# ===========================================================================

def test_nested_recheck_doors_and_inpage_write_refinement(tmp_path):
    """A nested re-check of a base the entry gate ALREADY requires
    (keycard here already sits second in the doors list) with
    NOTHING further measured on the candidate itself (the method
    literal sits on the ENCLOSING if, not this if's own conjuncts)
    earns no "narrower/write-scoped" refinement at all."""
    row = _row(tmp_path, "nested-recheck.jsp", (
        '<%\n'
        '    if (!bearerKeyMatches(request)\n'
        '            && !(isGatekept(session) && inPod(session, request, "gardens"))) {\n'
        '        response.sendError(403, "this garden is for the garden desk");\n'
        '        return;\n'
        '    }\n'
        '%>\n'
        '<p>entries</p>\n'
        '<%\n'
        '    if (request.getMethod().equalsIgnoreCase("post")) {\n'
        '        if (!isGatekept(session)) {\n'
        '            response.setStatus(403);\n'
        '            gardenEdits.reject();\n'
        '            return;\n'
        '        }\n'
        '        // the edited garden row is saved below\n'
        '    }\n'
        '%>\n'))
    assert row["access_doors"] == ["bearer", "keycard+inPod(gardens)"]
    assert row["access_gate"] == "bearer"
    assert row["access_refinements"] == []


def test_nested_recheck_inpage_refinement_fires_when_genuinely_measured(tmp_path):
    """The SAME shape, but with the method literal folded INTO the
    nested check's own condition (a single combined `if`) -- NOW a
    method literal is genuinely measured on the candidate itself, so
    the method-graduated wording legitimately fires."""
    row = _row(tmp_path, "nested-recheck-combined.jsp", (
        '<%\n'
        '    if (!bearerKeyMatches(request)\n'
        '            && !(isGatekept(session) && inPod(session, request, "gardens"))) {\n'
        '        response.setStatus(404);\n'
        '        gardenTrail.add("entry refused");\n'
        '        return;\n'
        '    }\n'
        '%>\n'
        '<p>entries</p>\n'
        '<%\n'
        '    if (!mode.equals("browse")) {\n'
        '        if (request.getMethod().equals("POST") && !isGatekept(session)) {\n'
        '            response.sendError(401, "sign in again to change the garden");\n'
        '            return;\n'
        '        }\n'
        '    }\n'
        '%>\n'))
    assert row["access_doors"] == ["bearer", "keycard+inPod(gardens)"]
    assert row["access_refinements"] == [
        "an additional, method-graduated check beyond the entry gate "
        "governs a subset of requests on this branch."]


# ===========================================================================
# The four named refinement shapes this schema draws out as
# explicitly NON-decomposable -- "the first recognizable door + a
# refinement string naming the site and the shape", never a door.
# ===========================================================================

def test_refinement_method_graduated_sibling_check(tmp_path):
    """The graduated shape: keycard AND
    inPod(gardens) is the entry gate; non-GET methods additionally
    require a NARROWER inPod scope -- a second, sibling entry-gate-shaped
    check naming no base credential of its own."""
    row = _row(tmp_path, "graduated.jsp", (
        '<%\n'
        '    if (!(isGatekept(session) && inPod(session, "gardens"))) {\n'
        '        response.sendError(403, "prunes are for the garden desk");\n'
        '        return;\n'
        '    }\n'
        '    // changing an prune needs the narrower desk\n'
        '    if (!request.getMethod().equals("GET")\n'
        '            && !inPod(session, "gardens:prune-edit")) {\n'
        '        pruneEdits.refuse();\n'
        '        response.setStatus(403);\n'
        '        return;\n'
        '    }\n'
        '%>\n'))
    assert row["access_doors"] == ["keycard+inPod(gardens)"]
    assert row["access_gate"] == "keycard"
    assert row["access_refinements"] == [
        "non-GET requests additionally require inPod(gardens:prune-edit) "
        "beyond the entry gate (method-graduated)."]


# ===========================================================================
# inPod behavior-preservation guards. The scope-
# capture qualifier is recognised from the scan CONFIG (qualifiers[].tag
# + capture_scope), not a hardcoded call name. These two guards pin the EXACT
# semantics of a hardcoded re.match("^inPod\\s*\\(", body) path, so the
# config-driven form is byte-identical to it on these shapes. Each one
# FAILS on a config-driven form that carries one of the two
# behavior deltas.
# ===========================================================================

def test_capture_scope_qualifier_tolerates_whitespace_before_paren(tmp_path):
    """DELTA 1: a hardcoded `inPod\\s*\\(` match lets a space between
    the call name and its paren still count, so the narrower check is
    recognised as a inPod qualifier and the method-graduated wording fires
    (the scope literal is not itself parsed across the space
    -- it falls back to the runtime-scope phrasing). The config-driven
    path must match the spaced call the same way; a form that
    misses it degrades to the generic wording."""
    row = _row(tmp_path, "graduated-spaced.jsp", (
        '<%\n'
        '    if (!(isGatekept(session) && inPod(session, "gardens"))) {\n'
        '        response.setStatus(404);\n'
        '        spacedTrail.add("entry refused");\n'
        '        return;\n'
        '    }\n'
        '    if (!inPod (session, "gardens:prune-edit")\n'
        '            && !"GET".equals(/* verb of the prune call */ request.getMethod())) {\n'
        '        spacedTrail.add("prune edit refused");\n'
        '        response.sendError(403, "prune edits need the narrower desk");\n'
        '        return;\n'
        '    }\n'
        '%>\n'))
    assert row["access_doors"] == ["keycard+inPod(gardens)"]
    assert row["access_refinements"] == [
        "non-GET requests additionally require inPod(a runtime-chosen scope) "
        "beyond the entry gate (method-graduated)."]


def test_inpage_capture_failure_stays_unmeasured_not_scope_none(tmp_path):
    """DELTA 2: a hardcoded in-page path sets a scope only when capture
    SUCCEEDS (a literal argument); a non-literal scope leaves it None, so the
    refinement falls back to the generic wording -- it never emits a scope
    measured-as-None. The config-driven path must keep that: set the tag
    only when a scope was actually captured."""
    row = _row(tmp_path, "inpage-runtime-scope.jsp", (
        '<%\n'
        '    if (!(isGatekept(session) && inPod(session, "gardens"))) {\n'
        '        response.sendError(401, "garden desk sign-in first");\n'
        '        return;\n'
        '    }\n'
        '%>\n'
        '<p>entries</p>\n'
        '<%\n'
        '    if (!tab.equals("summary")) {\n'
        '        if (inPod(session, request.getParameter("gardenScope"))\n'
        '                && !"get".equalsIgnoreCase(/* how the scoped edit was sent */ request.getMethod())) {\n'
        '            scopedEdits.block();\n'
        '            response.setStatus(403);\n'
        '            return;\n'
        '        }\n'
        '    }\n'
        '%>\n'))
    assert row["access_doors"] == ["keycard+inPod(gardens)"]
    # a capture-failure is UNMEASURED -- never "...require inPod(None) beyond..."
    assert row["access_refinements"] == [
        "an additional, method-graduated check beyond the entry gate "
        "governs a subset of requests on this branch."]
    assert not any("None" in r for r in row["access_refinements"])


def test_refinement_runtime_scope_request_parameter(tmp_path):
    """The runtime-scope shape: the inPod scope is chosen at
    runtime by a request parameter -- inexpressible as a static door."""
    row = _row(tmp_path, "runtime-scope.jsp", (
        '<%\n'
        '    if (!(isGatekept(session)\n'
        '            && inPod(session, request.getParameter("scope")))) {\n'
        '        response.sendError(403);\n'
        '        return;\n'
        '    }\n'
        '%>\n'))
    assert row["access_doors"] == ["keycard"]
    assert row["access_gate"] == "keycard"
    assert row["access_refinements"] == [
        "inPod scope is chosen at runtime (a request parameter, not a "
        "string literal) -- not statically resolvable; shown without a "
        "scope qualifier."]


# (the in-page write-door and include write-guard refinement shapes are
# asserted above, alongside the door-list tests they ride beside --
# nested-recheck and the include-derived quartet, respectively.)


# ===========================================================================
# Alternative idioms for the same units: the
# shapes above were fixtured as ONE compound if-condition each. The
# common idiom for several of the same units is textually
# different in ways the door-list schema still treats as the
# SAME semantic door -- each fixture below is authored fresh from
# that idiom's shape (nothing is copied here).
# ===========================================================================

def test_real_shape_boolean_assignment_or_two_doors(tmp_path):
    """The post-qualified idiom: `boolean X = bearerCheck() ||
    (keycard && quals...); if (!X) {refuse}` -- an OR at the TOP of the
    assignment's own right-hand side, no later positive-fallback if at
    all (that shape is Shape D, the INVERTED pair, a different file
    family). Still [bearer, keycard+post+origin+csrf], order preserved."""
    row = _row(tmp_path, "post-assigned.jsp", (
        '<%\n'
        '    boolean pullAllowed = bearerKeyMatches(request)\n'
        '        || (isGatekept(session) && guardForm(pullForm)\n'
        '            && request.getMethod().equals("POST") && refererIsLocal(request));\n'
        '    if (!pullAllowed) {\n'
        '        response.sendError(403, "feed pull refused");\n'
        '        return;\n'
        '    }\n'
        '%>\n'))
    assert row["access_doors"] == ["bearer", "keycard+post+origin+csrf"]
    assert row["access_gate"] == "bearer"


def test_real_shape_boolean_assignment_or_no_method(tmp_path):
    """The no-method idiom: the same boolean-
    assignment-OR shape, without a method qualifier -- [bearer,
    keycard+origin+csrf]."""
    row = _row(tmp_path, "assigned-no-method.jsp", (
        '<%\n'
        '    boolean reportOpen = bearerKeyMatches(request)\n'
        '        || (isGatekept(session) && guardForm(session, request)\n'
        '            && refererIsLocal(request));\n'
        '    if (!reportOpen) {\n'
        '        response.setStatus(403);\n'
        '        reportLog.note("report refused");\n'
        '        return;\n'
        '    }\n'
        '%>\n'))
    assert row["access_doors"] == ["bearer", "keycard+origin+csrf"]


def test_real_shape_graduated_separate_sequential_ifs(tmp_path):
    """The graduated idiom: THREE separate, sequential
    top-level ifs -- `!isGatekept(session)`, then immediately
    `!inPod(session, "gardens")`, then the method-graduated
    `!inPod(..., "gardens:prune-edit") && !request.getMethod().equals("GET")`.
    The schema reads the first two AS ONE combined door
    (`keycard+inPod(gardens)`); the third stays the refinement."""
    row = _row(tmp_path, "graduated-sequential.jsp", (
        '<%\n'
        '    if (!isGatekept(session)) {\n'
        '        response.sendError(401, "sign in at the garden desk");\n'
        '        return;\n'
        '    }\n'
        '    if (!inPod(session, "gardens")) {\n'
        '        response.setStatus(403);\n'
        '        pruneTrail.add("outside the garden desk");\n'
        '        return;\n'
        '    }\n'
        '    if (!inPod(session, "gardens:prune-edit")\n'
        '            && !request.getMethod().equals("GET")) {\n'
        '        readOnlyHits++;\n'
        '        response.sendError(403, "read-only for this desk");\n'
        '        return;\n'
        '    }\n'
        '%>\n'))
    assert row["access_doors"] == ["keycard+inPod(gardens)"]
    assert row["access_refinements"] == [
        "non-GET requests additionally require inPod(gardens:prune-edit) "
        "beyond the entry gate (method-graduated)."]


def test_real_shape_inverted_pair_identical_bare_if_twice(tmp_path):
    """The inverted-pair idiom, precisely: the WRAPPER
    `if (!mirrorCopy)` and the FINAL, refusing `if (!mirrorCopy)` are two
    textually IDENTICAL bare conditions (`if (!mirrorCopy)`, nothing
    else) -- the wrapper's own body never itself refuses (it only
    conditionally grants a fallback), so the resolver must try each
    candidate `if (!mirrorCopy)` in source order and use the FIRST one
    whose own body actually reaches a refusal, not just the first one it
    finds textually."""
    cfg = ScanConfig(
        access_gates=_DOOR_CFG.access_gates + [
            {"label": "bearer", "negated_call": "java.security.MessageDigest.isEqual"}],
        qualifiers=_DOOR_CFG.qualifiers)
    root = tmp_path / "repo"
    root.mkdir()
    (root / "inverted-exact.jsp").write_text((
        '<%\n'
        '    boolean mirrorCopy = refererIsLocal(mirrorPage)\n'
        '        && request.getMethod().equals("POST") && isGatekept(session);\n'
        '    if (!mirrorCopy) {\n'
        '        String wantedKey = System.getenv("SIGNER_PHRASE");\n'
        '        String heardKey = request.getHeader("X-Signer-Key");\n'
        '        if (wantedKey != null && !wantedKey.isEmpty() && null != heardKey\n'
        '                && /* heard key against the wanted phrase */ java.security.MessageDigest.isEqual(heardKey.getBytes("UTF-8"),\n'
        '                    ("Token " + wantedKey).getBytes("UTF-8"))) mirrorCopy = true;\n'
        '    }\n'
        '    if (!mirrorCopy) {\n'
        '        response.sendError(403, "mirror copy needs a desk sign-in or the pull key");\n'
        '        return;\n'
        '    }\n'
        '%>\n'), encoding="utf-8")
    row = _by_uid(_plane(root, cfg))["inverted-exact.jsp"]
    assert row["access_doors"] == ["keycard+post+origin", "bearer"]
    assert row["access_gate"] == "keycard"


def test_real_shape_sequential_fallback_not_nested_flatten(tmp_path):
    """The flatten idiom:
    THREE separate, SEQUENTIAL statements, no outer wrapping if at all
    (unlike the inverted pair's own nested shape) -- `boolean
    scoreRun = bearerCheck(); if (!scoreRun && (adminBase || keycardBase)
    && quals...) scoreRun = true; if (!scoreRun) {refuse}`. The positive
    fallback sits BESIDE the final refusing if, not nested inside its
    body -- still resolves the full flattened door list, order
    preserved."""
    row = _row(tmp_path, "sequential-fallback.jsp", (
        '<%\n'
        '    boolean scoreRun = bearerKeyMatches(request);\n'
        '    if (!scoreRun && (isAdminSession(session) || isGatekept(session))\n'
        '            && refererIsLocal(request) && guardForm(request))\n'
        '        scoreRun = true;\n'
        '    if (!scoreRun) {\n'
        '        response.sendError(401, "score pass needs a key or a sign-in");\n'
        '        return;\n'
        '    }\n'
        '%>\n'))
    assert row["access_doors"] == [
        "bearer", "admin-session+origin+csrf", "keycard+origin+csrf"]


def test_real_shape_runtime_scope_separate_sequential_ifs(tmp_path):
    """The runtime-scope idiom: TWO separate, sequential top-level
    ifs -- bare `!isGatekept(session)`, then immediately a bare
    `!inPod(session, <ternary-chosen scope>)` whose scope is not a
    literal at all (a runtime CHOICE between two literals, not a request
    parameter, but equally non-static). Door stays bare "keycard" (first
    recognizable door); the runtime-scope refinement still fires.

    The wording names the
    ACTUAL mechanism -- a ternary between two literals is "a runtime
    expression", never the more specific "a request parameter" claim
    (which is reserved for when `request.getParameter(` genuinely
    appears in the captured argument -- see the runtime-scope-param variant
    below)."""
    row = _row(tmp_path, "runtime-scope-ternary.jsp", (
        '<%\n'
        '    if (!isGatekept(session)) {\n'
        '        response.setStatus(403);\n'
        '        rotaTrail.add("no desk sign-in");\n'
        '        return;\n'
        '    }\n'
        '    if (!inPod(session, "swap".equals(mode) ? "rota:swap" : "rota:view")) {\n'
        '        response.sendError(404, "no rota for this desk");\n'
        '        return;\n'
        '    }\n'
        '%>\n'))
    assert row["access_doors"] == ["keycard"]
    assert row["access_refinements"] == [
        "inPod scope is chosen at runtime (a runtime expression, not a "
        "string literal) -- not statically resolvable; shown without a "
        "scope qualifier."]


def test_runtime_scope_request_parameter_names_the_actual_mechanism(tmp_path):
    """When the captured
    argument genuinely IS `request.getParameter(...)`, the refinement's
    wording correctly names that specific mechanism."""
    row = _row(tmp_path, "runtime-scope-param.jsp", (
        '<%\n'
        '    if (!isGatekept(session)) {\n'
        '        response.sendError(403, "flags are for the desk");\n'
        '        return;\n'
        '    }\n'
        '    if (!inPod(session, request.getParameter("flagScope"))) {\n'
        '        response.setStatus(404);\n'
        '        flagLookups.miss();\n'
        '        return;\n'
        '    }\n'
        '%>\n'))
    assert row["access_doors"] == ["keycard"]
    assert row["access_refinements"] == [
        "inPod scope is chosen at runtime (a request parameter, not a "
        "string literal) -- not statically resolvable; shown without a "
        "scope qualifier."]


# ===========================================================================
# Negatives this schema itself calls out.
# ===========================================================================

def test_negative_positive_conditional_widget_carries_no_doors(tmp_path):
    """The positive-widget shape: a POSITIVE isGatekept
    check that renders an extra widget -- never a refusal, never a gate,
    never a door."""
    row = _row(tmp_path, "positive-widget.jsp", (
        '<%\n'
        '    if (isGatekept(session)) {\n'
        '        // render extra widget -- never a refusal\n'
        '    }\n'
        '%>\n'))
    assert row["access_doors"] == []
    assert row["access_refinements"] == []
    assert row["access_gate"] == "public"


def test_negative_single_door(tmp_path):
    """The single-door shape: no live bearer code at
    all -- a single door, [keycard]."""
    row = _row(tmp_path, "single-door.jsp", (
        '<%\n'
        '    if (!isGatekept(session)) {\n'
        '        response.sendError(404, "no trail for this visitor");\n'
        '        return;\n'
        '    }\n'
        '%>\n'))
    assert row["access_doors"] == ["keycard"]
    assert row["access_gate"] == "keycard"
    assert row["access_refinements"] == []


def test_negative_internal_unit_carries_no_doors(tmp_path):
    """An internal fragment's shape: never itself
    HTTP-reachable -- routedness short-circuits before any door pattern
    ever runs."""
    root = tmp_path / "repo"
    (root / "WEB-INF" / "kit").mkdir(parents=True)
    (root / "WEB-INF" / "kit" / "internal-fragment.jsp").write_text(
        '<%!\n'
        '    public static boolean isGatekept(HttpSession session) {\n'
        '        if (!isGatekept(session)) { return false; }\n'
        '        return true;\n'
        '    }\n'
        '%>\n', encoding="utf-8")
    row = _by_uid(_plane(root, _DOOR_CFG))["WEB-INF/kit/internal-fragment.jsp"]
    assert row["routedness"] == "internal"
    assert row["access_gate"] == "internal"
    assert row["access_doors"] == []
    assert row["access_refinements"] == []


def test_negative_unverified_unit_carries_no_doors(tmp_path):
    """The unparseable shape (test_symbols_routedness.py): an unclosed
    <auth-constraint> inside a properly-closed <security-constraint> --
    parse_web_xml fails closed to UNKNOWN_UNPARSEABLE_PATTERN, which
    resolve_access_doors must resolve to the reserved "unverified" label
    with no doors at all, never a customer label, never "internal"."""
    root = tmp_path / "repo"
    root.mkdir()
    (root / "admin.jsp").write_text(
        '<%\n'
        '    if (!isGatekept(session)) { response.sendError(404, "no admin page here"); return; }\n'
        '%>\n', encoding="utf-8")
    web_inf = root / "WEB-INF"
    web_inf.mkdir()
    web_inf.joinpath("web.xml").write_text(
        "<?xml version=\"1.0\"?>\n"
        "<web-app>\n"
        "    <security-constraint>\n"
        "        <web-resource-collection>\n"
        "            <url-pattern>/admin.jsp</url-pattern>\n"
        "        </web-resource-collection>\n"
        "        <auth-constraint>\n"
        "    </security-constraint>\n"
        "</web-app>\n", encoding="utf-8")
    cfg = ScanConfig(access_gates=_DOOR_CFG.access_gates,
                     qualifiers=_DOOR_CFG.qualifiers)
    row = _by_uid(_plane(root, cfg))["admin.jsp"]
    assert row["access_gate"] == "unverified"
    assert row["access_doors"] == []
    assert row["access_refinements"] == []


def test_negative_container_role_unit_carries_no_doors(tmp_path):
    """The container-role shape (test_symbols_routedness.py): a role-bearing
    (non-empty) auth-constraint restricts the URL -- resolve_access_doors
    must resolve to "container-role" with no doors, never falling through
    to content matching or access_gate_default."""
    root = tmp_path / "repo"
    root.mkdir()
    (root / "admin.jsp").write_text(
        '<%\n'
        '    if (!isGatekept(session)) {\n'
        '        response.setStatus(404); adminTrail.add("hidden"); return;\n'
        '    }\n'
        '%>\n', encoding="utf-8")
    web_inf = root / "WEB-INF"
    web_inf.mkdir()
    web_inf.joinpath("web.xml").write_text(
        "<?xml version=\"1.0\"?>\n"
        "<web-app>\n"
        "    <security-constraint>\n"
        "        <web-resource-collection>\n"
        "            <url-pattern>/admin.jsp</url-pattern>\n"
        "        </web-resource-collection>\n"
        "        <auth-constraint>\n"
        "            <role-name>admin</role-name>\n"
        "        </auth-constraint>\n"
        "    </security-constraint>\n"
        "</web-app>\n", encoding="utf-8")
    cfg = ScanConfig(access_gates=_DOOR_CFG.access_gates,
                     qualifiers=_DOOR_CFG.qualifiers)
    row = _by_uid(_plane(root, cfg))["admin.jsp"]
    assert row["access_gate"] == "container-role"
    assert row["access_doors"] == []
    assert row["access_refinements"] == []


# ===========================================================================
# Fixtures reproduce the shapes under test -- a comparison, a bare
# boolean, a ternary -- never a substituted callable (a substituted
# callable hides these four).
# ===========================================================================

def test_b1_comparison_branch_is_unclassifiable_with_line_and_verbatim(tmp_path):
    """The flatten shape --
    `session.getAttribute("panelAccessId") != null` -- a COMPARISON, never
    a call. Never dropped silently: names the exact line and
    verbatim term, and sets doors_partial."""
    row = _row(tmp_path, "comparison-branch.jsp", (
        '<%\n'                                                            # L1
        '    boolean sortAllowed = bearerKeyMatches(request);\n'              # L2
        '    if (!sortAllowed && (session.getAttribute("panelAccessId") != null\n'   # L3
        '            || isGatekept(session)) && guardForm(response) && refererIsLocal(request))\n'  # L4
        '        sortAllowed = true;\n'                                   # L5
        '    if (!sortAllowed) {\n'                                       # L6
        '        response.setStatus(401);\n'
        '        sortTrail.add("refused");\n'
        '        return;\n'
        '    }\n'
        '%>\n'))
    assert row["access_doors"] == ["bearer", "keycard+origin+csrf"]
    assert row["doors_partial"] is True
    assert row["access_refinements"] == [
        'an alternative entry branch at L3 (`session.getAttribute('
        '"panelAccessId") != null`) this reader could not classify as a '
        'door -- the door list is partial']


def test_b1_bare_boolean_branch_is_unclassifiable(tmp_path):
    """A bare boolean identifier with NO bearer_idiom configured (so
    the bearer idiom never rescues it) is unclassifiable, named by line + verbatim."""
    row = _row(tmp_path, "bare-bool.jsp", (
        '<%\n'
        '    boolean legacyFlag = false;\n'
        '    if (!legacyFlag && !isGatekept(session)) {\n'
        '        response.sendError(404, "legacy page withdrawn");\n'
        '        return;\n'
        '    }\n'
        '%>\n'))
    assert row["access_doors"] == ["keycard"]
    assert row["doors_partial"] is True
    assert any("legacyFlag" in r for r in row["access_refinements"])
    assert any("L3" in r for r in row["access_refinements"])


def test_b1_no_unclassifiable_branch_leaves_doors_partial_false(tmp_path):
    """Negative: a fully-classified unit never sets doors_partial."""
    row = _row(tmp_path, "clean.jsp", (
        '<%\n'
        '    if (!bearerKeyMatches(request) && !isGatekept(session)) {\n'
        '        response.setStatus(401);\n'
        '        cleanPageRefusals++;\n'
        '        return;\n'
        '    }\n'
        '%>\n'))
    assert row["doors_partial"] is False


# ===========================================================================
# Two AND-ed base credentials in the SAME conjunct are CONJUNCTIVE.
# ===========================================================================

def test_b2_and_level_second_base_is_a_suffix_not_a_second_door(tmp_path):
    row = _row(tmp_path, "and-bases.jsp", (
        '<%\n'
        '    if (!(isGatekept(session) && isAdminSession(session))) {\n'
        '        response.sendError(403);\n'
        '        return;\n'
        '    }\n'
        '%>\n'))
    assert row["access_doors"] == ["keycard+admin-session"]
    assert row["access_gate"] == "keycard"


def test_b2_and_level_base_combines_with_qualifiers_too(tmp_path):
    row = _row(tmp_path, "and-bases-quals.jsp", (
        '<%\n'
        '    if (!(isGatekept(session) && isAdminSession(session) && refererIsLocal(request))) {\n'
        '        response.sendError(403, "admin desk, same site only");\n'
        '        return;\n'
        '    }\n'
        '%>\n'))
    assert row["access_doors"] == ["keycard+admin-session+origin"]


# ===========================================================================
# The boolean-assignment shape must respect entry-gate discipline.
# ===========================================================================

def test_b3_branch_scoped_boolean_assignment_never_gates_the_whole_unit(tmp_path):
    """A refusal NESTED inside an unrelated conditional block gates only
    that branch -- must never overwrite the unit's own access_gate."""
    row = _row(tmp_path, "branch-scoped.jsp", (
        '<%\n'
        '    if (someUnrelatedCondition) {\n'
        '        boolean branchSignedIn = isGatekept(session);\n'
        '        if (!branchSignedIn) {\n'
        '            response.sendError(403, "this branch needs a sign-in");\n'
        '            return;\n'
        '        }\n'
        '    }\n'
        '    // the rest of the page renders publicly otherwise\n'
        '%>\n'))
    assert row["access_doors"] == []
    assert row["access_gate"] == "public"


def test_b3_else_arm_boolean_assignment_never_gates_the_whole_unit(tmp_path):
    row = _row(tmp_path, "else-scoped.jsp", (
        '<%\n'
        '    if (somethingElse) {\n'
        '        // public branch\n'
        '    } else {\n'
        '        boolean elseSignedIn = isGatekept(session);\n'
        '        if (!elseSignedIn) {\n'
        '            response.setStatus(401);\n'
        '            elseArmTrail.add("refused");\n'
        '            return;\n'
        '        }\n'
        '    }\n'
        '%>\n'))
    assert row["access_doors"] == []
    assert row["access_gate"] == "public"


def test_b3_top_level_boolean_assignment_still_gates_normally(tmp_path):
    """Regression guard: an UNNESTED boolean-assignment gate is unaffected."""
    row = _row(tmp_path, "top-level-assign.jsp", (
        '<%\n'
        '    boolean pageSignedIn = isGatekept(session);\n'
        '    if (!pageSignedIn) {\n'
        '        response.sendError(404, "nothing here without a sign-in");\n'
        '        return;\n'
        '    }\n'
        '%>\n'))
    assert row["access_doors"] == ["keycard"]


# ===========================================================================
# Infinite recursion on a nested ternary carrying both && and || below
# top level must never crash the scan.
# ===========================================================================

def test_b4_ternary_with_nested_and_or_never_hangs_or_crashes(tmp_path):
    row = _row(tmp_path, "ternary.jsp", (
        '<%\n'
        '    if (!bearerKeyMatches(request)\n'
        '            && !(isGatekept(session)\n'
        '                 && (flag ? (checkA(request) && checkB(request))\n'
        '                          : (checkC(request) || checkD(request))))) {\n'
        '        response.sendError(403);\n'
        '        return;\n'
        '    }\n'
        '%>\n'))
    # the ternary sub-term is UNCLASSIFIABLE (recursion exhaustion), never a
    # crash and never a hang -- the whole scan survives; "keycard" is
    # STILL correctly extracted (isGatekept(session) is its own,
    # perfectly classifiable AND-level term in the same group -- only
    # the ternary's OWN, separate requirement is unclassifiable), and
    # the door list reads partial rather than silently complete.
    assert row["access_doors"] == ["bearer", "keycard"]
    assert row["doors_partial"] is True


# ===========================================================================
# Qualifier suffix order canonicalized to config DECLARATION order.
# ===========================================================================

def test_m2_source_order_a_produces_canonical_string(tmp_path):
    row_a = _row(tmp_path, "order-a.jsp", (
        '<%\n'
        '    if (!(isGatekept(session) && refererIsLocal(request) && guardForm(request, response))) {\n'
        '        response.sendError(403);\n'
        '        return;\n'
        '    }\n'
        '%>\n'))
    assert row_a["access_doors"] == ["keycard+origin+csrf"]


def test_m2_source_order_b_produces_the_same_canonical_string(tmp_path):
    """The SAME two qualifiers, written in the OPPOSITE source order --
    must produce the IDENTICAL canonical door string as order A above."""
    row_b = _row(tmp_path, "order-b.jsp", (
        '<%\n'
        '    if (!(isGatekept(session) && guardForm(request, response) && refererIsLocal(request))) {\n'
        '        response.setStatus(403);\n'
        '        orderTrail.add("b refused");\n'
        '        return;\n'
        '    }\n'
        '%>\n'))
    assert row_b["access_doors"] == ["keycard+origin+csrf"]


# ===========================================================================
# A qualifier-level OR expands into multiple doors, never a
# conjunction, never vanishing.
# ===========================================================================

def test_m3_qualifier_level_or_expands_into_two_doors(tmp_path):
    row = _row(tmp_path, "qual-or.jsp", (
        '<%\n'
        '    if (!(isGatekept(session) && (!guardForm(request, response) && !refererIsLocal(request)))) {\n'
        '        response.sendError(403);\n'
        '        return;\n'
        '    }\n'
        '%>\n'))
    assert row["access_doors"] == ["keycard+csrf", "keycard+origin"]


# ===========================================================================
# Fold EVERY consecutive qualifier-only if; a method-literal if folds
# as the configured qualifier instead of aborting.
# ===========================================================================

def test_m4_every_consecutive_qualifier_only_if_folds(tmp_path):
    row = _row(tmp_path, "fold-every.jsp", (
        '<%\n'
        '    if (!isGatekept(session)) {\n'
        '        response.sendError(401, "sign in first");\n'
        '        return;\n'
        '    }\n'
        '    if (!refererIsLocal(request)) {\n'
        '        response.setStatus(403);\n'
        '        foldTrail.add("foreign referer");\n'
        '        return;\n'
        '    }\n'
        '    if (!guardForm(request, response)) {\n'
        '        response.sendError(403, "form token missing");\n'
        '        return;\n'
        '    }\n'
        '%>\n'))
    assert row["access_doors"] == ["keycard+origin+csrf"]
    assert row["access_refinements"] == []


def test_m4_method_literal_if_folds_as_configured_qualifier(tmp_path):
    row = _row(tmp_path, "fold-method.jsp", (
        '<%\n'
        '    if (!isGatekept(session)) {\n'
        '        response.setStatus(404);\n'
        '        methodTrail.add("no sign-in");\n'
        '        return;\n'
        '    }\n'
        '    // the form is only ever posted\n'
        '    if (!request.getMethod().equals("POST")) {\n'
        '        methodTrail.add("not a post");\n'
        '        response.sendError(403, "this form only takes a post");\n'
        '        return;\n'
        '    }\n'
        '%>\n'))
    assert row["access_doors"] == ["keycard+post"]
    assert row["access_refinements"] == []


def test_m4_fold_stops_at_first_non_foldable_sibling(tmp_path):
    """The fold streak ends the moment a sibling if isn't qualifier-only
    -- the graduated shape: fold #1 succeeds, then a
    method-graduated (unconfigured "GET") if stays a refinement."""
    row = _row(tmp_path, "fold-stops.jsp", (
        '<%\n'
        '    if (!isGatekept(session)) {\n'
        '        response.setStatus(403);\n'
        '        stopTrail.add("no sign-in");\n'
        '        return;\n'
        '    }\n'
        '    if (!inPod(session, "gardens")) {\n'
        '        response.sendError(404, "no garden desk here");\n'
        '        return;\n'
        '    }\n'
        '    if (!inPod(session, "gardens:prune-edit")\n'
        '            && !request.getMethod().equals("GET")) {\n'
        '        stopTrail.add("prune edit refused");\n'
        '        response.sendError(403, "prune edits are for the narrower desk");\n'
        '        return;\n'
        '    }\n'
        '%>\n'))
    assert row["access_doors"] == ["keycard+inPod(gardens)"]
    assert row["access_refinements"] == [
        "non-GET requests additionally require inPod(gardens:prune-edit) "
        "beyond the entry gate (method-graduated)."]


# ===========================================================================
# A NEGATED qualifier is never a suffix -- it's a denial refinement.
# ===========================================================================

def test_m5_negated_qualifier_is_never_a_suffix(tmp_path):
    row = _row(tmp_path, "negated-qual.jsp", (
        '<%\n'
        '    if (!(isGatekept(session) && !refererIsLocal(request))) {\n'
        '        response.sendError(403, "only reachable from outside links");\n'
        '        return;\n'
        '    }\n'
        '%>\n'))
    assert row["access_doors"] == ["keycard"]
    assert "+origin" not in row["access_doors"][0]
    assert any("denies this door when satisfied" in r for r in row["access_refinements"])
    assert any("origin" in r for r in row["access_refinements"])


# ===========================================================================
# A parenthesized sub-group re-splits on its own top-level && (the
# redundant-grouping case, all-positive).
# ===========================================================================

def test_m6_redundant_nested_and_group_flattens_correctly(tmp_path):
    row = _row(tmp_path, "redundant-group.jsp", (
        '<%\n'
        '    if (!(isGatekept(session) && (refererIsLocal(request) && guardForm(request, response)))) {\n'
        '        response.sendError(403);\n'
        '        return;\n'
        '    }\n'
        '%>\n'))
    assert row["access_doors"] == ["keycard+origin+csrf"]


# ===========================================================================
# Engine-emitted door validation at the seam -- a captured scope that
# is not door-string-shaped degrades to the bare base door + a refinement.
# ===========================================================================

def test_m7_unrenderable_captured_scope_degrades_to_bare_base(tmp_path):
    """inPod's own scope literal, if it captures a PAREN character (a
    door string's own grammar forbids parens outside the qualifier's own
    scope wrapper), degrades to the bare base
    door plus a naming refinement rather than emitting a broken chip."""
    row = _row(tmp_path, "weird-scope.jsp", (
        '<%\n'
        '    if (!(isGatekept(session) && inPod(session, "fin(ance)"))) {\n'
        '        response.sendError(403);\n'
        '        return;\n'
        '    }\n'
        '%>\n'))
    assert row["access_doors"] == ["keycard"]
    assert any("not renderable as a plain door string" in r for r in row["access_refinements"])


def test_minor_whitespace_in_captured_scope_degrades_to_bare_base(tmp_path):
    """_DOOR_STRING_RX's
    scope body is `[A-Za-z0-9_.:-]+` -- no whitespace, no
    second '+', non-empty. A captured scope containing a space is not a
    plain, renderable door-string scope; degrades the same way a stray
    paren does (the stray-paren test above)."""
    row = _row(tmp_path, "space-scope.jsp", (
        '<%\n'
        '    if (!(isGatekept(session) && inPod(session, "big garden"))) {\n'
        '        response.sendError(403);\n'
        '        return;\n'
        '    }\n'
        '%>\n'))
    assert row["access_doors"] == ["keycard"]
    assert any("not renderable as a plain door string" in r for r in row["access_refinements"])


# ===========================================================================
# The generic method-graduated refinement fires ONLY when something
# was actually measured on that if -- never a mechanism the engine never saw.
# ===========================================================================

def test_m8_no_refinement_when_nothing_recognizable_was_measured(tmp_path):
    """A second, doorless, all-negated sibling if whose terms are
    entirely unrecognized (no method literal, no configured qualifier
    call) contributes ONLY the unclassifiable notes -- never the generic
    method-graduated placeholder sentence."""
    row = _row(tmp_path, "nothing-measured.jsp", (
        '<%\n'
        '    if (!isGatekept(session)) {\n'
        '        response.setStatus(401);\n'
        '        measureTrail.add("no sign-in");\n'
        '        return;\n'
        '    }\n'
        '    if (!somethingElseEntirely(request) && !somethingElseAgain(request)) {\n'
        '        response.sendError(404, "nothing to measure here");\n'
        '        return;\n'
        '    }\n'
        '%>\n'))
    assert row["access_doors"] == ["keycard"]
    assert not any("method-graduated" in r for r in row["access_refinements"])


# ===========================================================================
# include_gates ACCUMULATE over every matching rule; the pattern
# decomposer still runs on the includer's own text.
# ===========================================================================

def test_m9_include_gates_accumulate_over_multiple_matches(tmp_path):
    cfg = ScanConfig(
        access_gates=_DOOR_CFG.access_gates,
        qualifiers=_DOOR_CFG.qualifiers,
        include_gates=[
            {"include": "kit/front-gate.jspf",
             "doors": ["bearer", "keycard"],
             "refinements": ["write-side guard: POST/PUT/DELETE/PATCH "
                             "additionally require CSRF-or-same-origin"]},
            {"include": "kit/op-scope-gate.jspf",
             "doors": [],
             "refinements": ["scope-restricted via op-scope-gate -- "
                             "the scope is named in the page"]},
        ])
    root = tmp_path / "repo"
    root.mkdir()
    (root / "two-includes.jsp").write_text(
        '<%@ include file="/WEB-INF/kit/front-gate.jspf" %>\n'
        '<%@ include file="/WEB-INF/kit/op-scope-gate.jspf" %>\n'
        '<%! %>\n', encoding="utf-8")
    row = _by_uid(_plane(root, cfg))["two-includes.jsp"]
    assert row["access_doors"] == ["bearer", "keycard"]
    assert row["access_refinements"] == [
        "write-side guard: POST/PUT/DELETE/PATCH additionally require "
        "CSRF-or-same-origin",
        "scope-restricted via op-scope-gate -- the scope is named in the page"]


def test_m9_pattern_decomposer_still_runs_on_includer_own_text(tmp_path):
    """An includer that ALSO has its own inline qualifier check merges
    both -- the include-derived doors AND the page's own additional
    pattern-decomposed contributions, never a first-match short-circuit
    that drops the page's own text."""
    cfg = ScanConfig(
        access_gates=_DOOR_CFG.access_gates,
        qualifiers=_DOOR_CFG.qualifiers,
        include_gates=[
            {"include": "kit/front-gate.jspf",
             "doors": ["bearer", "keycard"],
             "refinements": ["write-side guard: POST/PUT/DELETE/PATCH "
                             "additionally require CSRF-or-same-origin"]},
        ])
    root = tmp_path / "repo"
    root.mkdir()
    (root / "includer-with-own-check.jsp").write_text(
        '<%@ include file="/WEB-INF/kit/front-gate.jspf" %>\n'
        '<%\n'
        '    if (!isAdminSession(session)) {\n'
        '        response.setStatus(403);\n'
        '        includerTrail.add("not an admin");\n'
        '        return;\n'
        '    }\n'
        '%>\n', encoding="utf-8")
    row = _by_uid(_plane(root, cfg))["includer-with-own-check.jsp"]
    assert row["access_doors"] == ["bearer", "keycard", "admin-session"]


# ===========================================================================
# The inline env-secret bearer idiom.
# ===========================================================================

_BEARER_IDIOM_CFG = {"compare_call": "MessageDigest.isEqual(", "env_call": "getenv("}


def test_m11_env_secret_bare_boolean_classifies_as_bearer(tmp_path):
    """An env-secret shape, authored fresh: a bare
    boolean variable assigned true by a constant-time compare involving
    an env secret -- never itself callable, no negated_call rule can
    name it directly. Turns [keycard+origin+csrf] (the partial
    result without the bearer idiom) into the expected [bearer, keycard+origin+csrf]."""
    cfg = ScanConfig(
        access_gates=_DOOR_CFG.access_gates,
        qualifiers=_DOOR_CFG.qualifiers,
        bearer_idiom=_BEARER_IDIOM_CFG)
    root = tmp_path / "repo"
    root.mkdir()
    (root / "env-secret.jsp").write_text(
        '<%\n'
        '    boolean keyHeaderValid = false;\n'
        '    String presentedKey = request.getHeader("X-Signer-Key");\n'
        '    String pullPhrase = System.getenv("SIGNER_PHRASE");\n'
        '    if (pullPhrase != null && null != presentedKey &&\n'
        '            /* presented key matched to the pull phrase */ java.security.MessageDigest.isEqual(presentedKey.getBytes(),\n'
        '                pullPhrase.getBytes())) {\n'
        '        keyHeaderValid = true;\n'
        '    }\n'
        '    if (!keyHeaderValid\n'
        '            && !(isGatekept(session) && refererIsLocal(request) && guardForm(request, response))) {\n'
        '        response.sendError(401, "signer board needs the pull key or a desk sign-in");\n'
        '        return;\n'
        '    }\n'
        '%>\n', encoding="utf-8")
    row = _by_uid(_plane(root, cfg))["env-secret.jsp"]
    assert row["access_doors"] == ["bearer", "keycard+origin+csrf"]
    assert row["access_gate"] == "bearer"
    assert row["doors_partial"] is False


def test_m11_without_bearer_idiom_configured_stays_partial(tmp_path):
    """Regression guard: with NO bearer_idiom configured, the SAME
    shape stays partial (the still-correct fallback) --
    proving the bearer idiom is additive, never silently assumed."""
    row = _row(tmp_path, "env-secret-no-idiom.jsp", (
        '<%\n'
        '    String signerPhrase = System.getenv("SIGNER_PHRASE");\n'
        '    boolean keyHeaderValid = false;\n'
        '    if (null != signerPhrase\n'
        '            && /* offered key held to the signer phrase */ java.security.MessageDigest.isEqual(offeredKey.getBytes(), signerPhrase.getBytes())) {\n'
        '        keyHeaderValid = true;\n'
        '    }\n'
        '    if (!keyHeaderValid\n'
        '            && !(isGatekept(session) && refererIsLocal(request) && guardForm(signerForm))) {\n'
        '        response.sendError(403, "signer pull refused");\n'
        '        return;\n'
        '    }\n'
        '%>\n'))
    assert row["access_doors"] == ["keycard+origin+csrf"]
    assert row["doors_partial"] is True


def test_m11_shape_d_own_variable_name_collides_with_bearer_idiom_evidence(tmp_path):
    """The inverted pair's
    shape is Shape D (`boolean copyOpen = <base> && <qualifiers>;` then a
    NESTED fallback that sets `copyOpen = true` via a constant-time compare
    against an env secret, then `if (!copyOpen) {refuse}`) -- and its OWN
    fallback evidence (a MessageDigest.isEqual(...) call plus a
    System.getenv(...) call) is EXACTLY what the bearer_idiom scanner
    looks for. Taking "copyOpen" itself as a bearer_
    idiom candidate would let the main loop short-circuit the bare `!copyOpen`
    conjunct as a bare ["bearer"] BEFORE Shape D's own, more complete
    handler ever runs -- dropping the keycard+post+origin door entirely.
    The bearer idiom must defer to Shape D whenever the SAME variable is ALSO
    declared via a non-literal `boolean VAR = <expression>;` elsewhere in
    the unit (only a bare `= true`/`= false` literal, the env-secret
    shape, stays a genuine bearer-idiom candidate)."""
    cfg = ScanConfig(
        access_gates=_DOOR_CFG.access_gates + [
            {"label": "bearer", "negated_call": "java.security.MessageDigest.isEqual"}],
        qualifiers=_DOOR_CFG.qualifiers,
        bearer_idiom=_BEARER_IDIOM_CFG)
    root = tmp_path / "repo"
    root.mkdir()
    (root / "own-variable-collision.jsp").write_text(
        '<%\n'
        '    boolean copyOpen = isGatekept(pageSession)\n'
        '            && request.getMethod().equals("POST")\n'
        '            && refererIsLocal(copyPage);\n'
        '    if (!copyOpen) {\n'
        '        String signerPhrase = System.getenv("SIGNER_PHRASE");\n'
        '        String sentKey = request.getHeader("X-Signer-Key");\n'
        '        if (signerPhrase != null && sentKey != null && !signerPhrase.isEmpty() &&\n'
        '                /* sent key, then the token form of the phrase */ java.security.MessageDigest.isEqual(sentKey.getBytes(StandardCharsets.UTF_8),\n'
        '                    ("Token " + signerPhrase).getBytes(StandardCharsets.UTF_8))) copyOpen = true;\n'
        '    }\n'
        '    if (!copyOpen) {\n'
        '        response.setStatus(403);\n'
        '        copyGarden.markRefused();\n'
        '        return;\n'
        '    }\n'
        '%>\n', encoding="utf-8")
    row = _by_uid(_plane(root, cfg))["own-variable-collision.jsp"]
    assert row["access_doors"] == ["keycard+post+origin", "bearer"]
    assert row["access_gate"] == "keycard"
    assert row["doors_partial"] is False
    assert row["access_refinements"] == []


def test_b1_ordinary_null_and_empty_defensive_preconditions_are_not_doors(tmp_path):
    """The SAME fallback shape as above
    ANDs three ubiquitous Java NPE-guard preconditions (`null != given`,
    `phrase != null`, `!phrase.isEmpty()`) beside the real bearer check.
    A blanket "flag anything unrecognized" policy would
    misfire on these three ordinary preconditions (and, via an emptied-
    out self-guard, produce a FOURTH, spurious empty-verbatim
    unclassifiable branch) -- none of the four is a real alternative
    entry branch. `_is_ignorable_precondition_term` recognizes the
    precondition shapes; the empty-group guard in
    `_boolean_assignment_doors` stops the self-guard-only condition from
    ever reaching the classifier at all."""
    cfg = ScanConfig(
        access_gates=_DOOR_CFG.access_gates + [
            {"label": "bearer", "negated_call": "java.security.MessageDigest.isEqual"}],
        qualifiers=_DOOR_CFG.qualifiers,
        bearer_idiom=_BEARER_IDIOM_CFG)
    root = tmp_path / "repo"
    root.mkdir()
    (root / "defensive-preconditions.jsp").write_text(
        '<%\n'
        '    boolean syncOpen = refererIsLocal(syncPage)\n'
        '            && request.getMethod().equals("POST")\n'
        '            && isGatekept(session);\n'
        '    if (!syncOpen) {\n'
        '        String given = request.getHeader("X-Signer-Key");\n'
        '        String phrase = System.getenv("SIGNER_PHRASE");\n'
        '        if (null != given && phrase != null && !phrase.isEmpty()\n'
        '                && /* the given key, held to the phrase in constant time */ java.security.MessageDigest.isEqual(given.getBytes(),\n'
        '                    ("Token " + phrase).getBytes())) {\n'
        '            syncOpen = true;\n'
        '        }\n'
        '    }\n'
        '    if (!syncOpen) {\n'
        '        response.sendError(403, "mirror sync needs a desk sign-in or the pull key");\n'
        '        return;\n'
        '    }\n'
        '%>\n', encoding="utf-8")
    row = _by_uid(_plane(root, cfg))["defensive-preconditions.jsp"]
    assert row["doors_partial"] is False
    assert row["access_refinements"] == []
    assert "" not in row["access_refinements"]


# ===========================================================================
# Same family as the unclassifiable-branch tests: the fail-closed posture holds on every return
# path of _resolve_pattern_doors/resolve_access_doors.
# ===========================================================================

def test_unit_gated_only_by_an_unclassifiable_check_reads_unverified(tmp_path):
    """A unit whose ONLY entry-gate-shaped refusing `if` is entirely
    unclassifiable (a comparison, no configured base at all) and has NO
    later gate and NO Shape D fallback must NEVER silently export the
    fail-open `public` default -- `unverified`, doors=[], doors_partial
    true, with a refinement naming why."""
    row = _row(tmp_path, "admin-only-page.jsp", (
        '<%\n'
        '    if (!(session.getAttribute("panelAccessId") != null)) {\n'
        '        response.sendError(403);\n'
        '        return;\n'
        '    }\n'
        '%>\n'))
    assert row["access_gate"] == "unverified"
    assert row["access_doors"] == []
    assert row["doors_partial"] is True
    assert len(row["access_refinements"]) == 1
    assert 'session.getAttribute("panelAccessId") != null' in row["access_refinements"][0]


def test_earlier_doorless_gate_forces_unverified_even_though_a_later_gate_wins(tmp_path):
    """Two SEPARATE, sequential refusing `if`s -- the FIRST entirely
    unclassifiable (a comparison), the SECOND a genuine, classifiable
    gatehall check. The legacy `gate` label must never silently claim
    "keycard" when an EARLIER, unknowable alternative actually came
    first in source order -- `unverified`, but the classified door from
    the second gate still appears in the doors list (doors are never
    lost, only the single-label legacy field turns fail-closed)."""
    row = _row(tmp_path, "two-gates-page.jsp", (
        '<%\n'
        '    if (!(session.getAttribute("panelAccessId") != null)) {\n'
        '        response.sendError(403, "no panel badge");\n'
        '        return;\n'
        '    }\n'
        '    if (!isGatekept(session)) {\n'
        '        response.setStatus(401);\n'
        '        gateNotes.add("second gate refused");\n'
        '        return;\n'
        '    }\n'
        '%>\n'))
    assert row["access_gate"] == "unverified"
    assert row["access_doors"] == ["keycard"]
    assert row["doors_partial"] is True


def test_bare_return_guard_never_escalates_to_unverified(tmp_path):
    """Regression guard: an
    ordinary defensive guard shaped like `if (!x) { ...; return; }` with
    NO hard server-side refusal marker (no response.sendError/setStatus,
    no login redirect) is common, harmless CLIENT-SIDE-style code (e.g.
    a JS `if (!window.someGlobal) return;`, or the same idiom in a JSP
    helper method) that has nothing to do with access control. The
    The fail-closed escalation is scoped to a HARD refusal
    marker only -- this must stay `public`, never a false `unverified`
    security finding. Escalating this exact shape would flood an
    inventory with units wrongly marked unverified."""
    row = _row(tmp_path, "ordinary-guard.jsp", (
        '<%\n'
        '    if (!window.someGlobal) {\n'
        '        return;\n'
        '    }\n'
        '%>\n'))
    assert row["access_gate"] == "public"
    assert row["access_doors"] == []
    assert row["doors_partial"] is False


def test_405_method_guard_never_escalates_to_unverified(tmp_path):
    """Regression guard:
    a shape with a negated method-literal comparison
    whose branch answers 405 and returns -- IS a hard
    sendError/setStatus refusal, but 405 (Method Not Allowed) is
    REQUEST-SHAPE validation, not an access-control decision. Limited
    to 401/403 only (_ACCESS_DENIED_STATUS_RX) -- this must stay
    `public`, not a false `unverified` security finding."""
    row = _row(tmp_path, "method-guard.jsp", (
        '<%\n'
        '    // a lead is only ever replaced whole\n'
        '    if (!"PUT".equals(request.getMethod())) {\n'
        '        leadDesk.noteWrongVerb();\n'
        '        response.setStatus(405);\n'
        '        return;\n'
        '    }\n'
        '%>\n'))
    assert row["access_gate"] == "public"
    assert row["access_doors"] == []
    assert row["doors_partial"] is False


def test_method_guard_never_escalates_regardless_of_status_code(tmp_path):
    """The SAME method-
    literal shape, but with a genuine 403 -- the 405/403 exclusion is
    BY SHAPE (a negated method-literal comparison is REQUEST-SHAPE
    validation, recognized the same way regardless of whether a door
    accompanies it), never by status code. A standalone method guard is
    never a gate and never escalates, 403 included -- a
    status-code-only cut would escalate it to
    unverified, the outcome this test
    forbids."""
    row = _row(tmp_path, "method-guard-403.jsp", (
        '<%\n'
        '    // a purge report is read, never purged from here\n'
        '    if (!"GET".equals(request /* the purge call */ .getMethod())) {\n'
        '        purgeLog.skipWrite();\n'
        '        response.sendError(403, "purge reports are read-only");\n'
        '        return;\n'
        '    }\n'
        '%>\n'))
    assert row["access_gate"] == "public"
    assert row["access_doors"] == []
    assert row["doors_partial"] is False


# ===========================================================================
# Shape D: an unclassifiable
# FIRST AND-conjunct of a boolean-assignment's own declaration RHS forces
# the legacy label to `unverified`, even though a LATER conjunct in the
# SAME declaration classifies fine (an OR-of-alternatives, by contrast,
# never triggers this -- see test_clause4_boolean_assignment_then_negated_
# variable in test_symbols_negref.py, the no-method
# shape, which stays "keycard").
# ===========================================================================

def test_m1_shape_d_unclassifiable_first_and_conjunct_forces_unverified(tmp_path):
    row = _row(tmp_path, "shape-d-first-conjunct.jsp", (
        '<%\n'
        '    boolean panelOpen = session.getAttribute("panelAccessId") != null\n'
        '              && isGatekept(session);\n'
        '    if (!panelOpen) {\n'
        '        response.sendError(403, "panel closed");\n'
        '        return;\n'
        '    }\n'
        '%>\n'))
    assert row["access_gate"] == "unverified"
    assert "keycard" in row["access_doors"][0]
    assert row["doors_partial"] is True


def test_m1_shape_d_classifiable_first_and_conjunct_keeps_the_legacy_label(tmp_path):
    """Same shape, conjuncts swapped -- the FIRST is classifiable, so the
    legacy label stays trusted even though the SECOND conjunct is not."""
    row = _row(tmp_path, "shape-d-first-conjunct-ok.jsp", (
        '<%\n'
        '    boolean deskOpen = isGatekept(session)\n'
        '              && session.getAttribute("panelAccessId") != null;\n'
        '    if (!deskOpen) {\n'
        '        response.setStatus(403);\n'
        '        deskNotes.add("panel badge missing");\n'
        '        return;\n'
        '    }\n'
        '%>\n'))
    assert row["access_gate"] == "keycard"
    assert row["doors_partial"] is True


# ===========================================================================
# Fold path: a folded
# qualifier suffix is re-canonicalized through the door's OWN existing
# suffixes, never blindly concatenated -- proven by a fold suffix that
# belongs BEFORE an existing one in declaration order.
# ===========================================================================

def test_m2_fold_path_recanonicalizes_instead_of_blind_concatenation(tmp_path):
    """_DOOR_CFG's own qualifier order is post, origin, csrf, inPod. The
    primary gate captures csrf directly on EVERY door (bearer included --
    a sibling qualifier-only fold applies uniformly to all current
    doors); the fold's OWN new
    suffix (+origin) must be RE-SORTED before csrf in "keycard"'s door
    string, never blindly appended after it (which would have produced
    the wrong "keycard+csrf+origin")."""
    row = _row(tmp_path, "fold-recanon.jsp", (
        '<%\n'
        '    if (!bearerKeyMatches(request) && !(isGatekept(session) && guardForm(foldForm))) {\n'
        '        response.setStatus(401);\n'
        '        foldNotes.add("no key and no signed form");\n'
        '        return;\n'
        '    }\n'
        '    if (!refererIsLocal(request)) {\n'
        '        response.sendError(403, "fold accepts same-site posts only");\n'
        '        return;\n'
        '    }\n'
        '%>\n'))
    assert row["access_doors"] == ["bearer+origin", "keycard+origin+csrf"]


# ===========================================================================
# Bearer idiom, over-corroboration: the
# env_call/Authorization evidence must be found inside the compare-if's
# OWN condition or its operands' own declarations -- never merely
# somewhere else in the unit -- and the assignment must be the body's
# SOLE effect.
# ===========================================================================

def test_m11_unrelated_getenv_and_unrelated_compare_never_corroborate(tmp_path):
    """A unit that reads an env var for ONE purpose (a feature flag) and
    separately constant-time-compares something else ENTIRELY unrelated
    (never touching that env var) must NOT get a fabricated bearer door
    from the mere coincidence of both idioms appearing in the same file."""
    cfg = ScanConfig(
        access_gates=_DOOR_CFG.access_gates,
        qualifiers=_DOOR_CFG.qualifiers,
        bearer_idiom=_BEARER_IDIOM_CFG)
    root = tmp_path / "repo"
    root.mkdir()
    (root / "unrelated-idioms.jsp").write_text(
        '<%\n'
        '    boolean matched = false;\n'
        '    String featureFlag = System.getenv("FEATURE_X_ENABLED");\n'
        '    if (MessageDigest.isEqual(\n'
        '            draftDigest, savedDigest)) {\n'
        '        matched = true;\n'
        '    }\n'
        '    if (!matched && !isGatekept(session)) {\n'
        '        response.sendError(403, "drafts differ and no desk sign-in");\n'
        '        return;\n'
        '    }\n'
        '%>\n', encoding="utf-8")
    row = _by_uid(_plane(root, cfg))["unrelated-idioms.jsp"]
    assert "bearer" not in row["access_doors"]
    assert row["access_gate"] == "unverified"


def test_m11_body_with_extra_effect_beside_the_assignment_never_qualifies(tmp_path):
    """The SAME compare-if shape, but its body does ADDITIONAL work
    alongside the assignment (an audit log call) -- the assignment is no
    longer the body's SOLE effect, so the bearer idiom must not recognize it."""
    cfg = ScanConfig(
        access_gates=_DOOR_CFG.access_gates,
        qualifiers=_DOOR_CFG.qualifiers,
        bearer_idiom=_BEARER_IDIOM_CFG)
    root = tmp_path / "repo"
    root.mkdir()
    (root / "extra-effect.jsp").write_text(
        '<%\n'
        '    boolean keyHeaderValid = false;\n'
        '    String pullPhrase = System.getenv("SIGNER_PHRASE");\n'
        '    if (pullPhrase != null && MessageDigest.isEqual(\n'
        '            pullPhrase.getBytes(StandardCharsets.UTF_8), heardKey)) {\n'
        '        signerTrail.note("pull key compared");\n'
        '        keyHeaderValid = true;\n'
        '    }\n'
        '    if (!keyHeaderValid\n'
        '            && !(guardForm(request) && isGatekept(session) && refererIsLocal(request))) {\n'
        '        response.setStatus(403);\n'
        '        signerTrail.note("pull refused");\n'
        '        return;\n'
        '    }\n'
        '%>\n', encoding="utf-8")
    row = _by_uid(_plane(root, cfg))["extra-effect.jsp"]
    assert row["access_doors"] == ["keycard+origin+csrf"]
    assert row["doors_partial"] is True


def test_m11_trailing_break_after_the_assignment_still_qualifies(tmp_path):
    """Regression guard: the env-secret
    shape's v12GateOk sits inside a `for`
    loop over candidate env keys, and the assignment is idiomatically
    followed by a bare `break;` to exit once a match is found. A
    trailing break/continue is CONTROL FLOW, not a further effect, and
    must NOT disqualify the assignment from the bearer idiom (unlike a genuine extra
    statement BEFORE the assignment, still covered by the test above)."""
    cfg = ScanConfig(
        access_gates=_DOOR_CFG.access_gates,
        qualifiers=_DOOR_CFG.qualifiers,
        bearer_idiom=_BEARER_IDIOM_CFG)
    root = tmp_path / "repo"
    root.mkdir()
    (root / "loop-break.jsp").write_text(
        '<%\n'
        '    boolean v12GateOk = false;\n'
        '    String[] phraseNames = { "PANEL_SIGNER_PHRASE", "SIGNER_PHRASE" };\n'
        '    for (String phraseName : phraseNames) {\n'
        '        String expected = System.getenv(phraseName);\n'
        '        if (expected != null\n'
        '                && MessageDigest.isEqual(presented, expected.strip().getBytes(UTF_8))) {\n'
        '            v12GateOk = true; break;\n'
        '        }\n'
        '    }\n'
        '    if (!v12GateOk\n'
        '            && !(isGatekept(session) && guardForm(boardForm) && refererIsLocal(request))) {\n'
        '        response.sendError(401, "board pull needs a signer phrase or a desk sign-in");\n'
        '        return;\n'
        '    }\n'
        '%>\n', encoding="utf-8")
    row = _by_uid(_plane(root, cfg))["loop-break.jsp"]
    assert row["access_doors"] == ["bearer", "keycard+origin+csrf"]
    assert row["access_gate"] == "bearer"
    assert row["doors_partial"] is False


# ===========================================================================
# An UNPARENTHESIZED ternary whose branches carry '&&'/'||' reads as
# ONE honest, unsplit unclassifiable term -- the naive AND/OR
# splitter (which tracks only paren depth) would otherwise mis-split
# it into multiple disconnected, separately-unclassifiable fragments.
# ===========================================================================

def test_b1_unparenthesized_ternary_branches_read_as_one_refinement(tmp_path):
    row = _row(tmp_path, "unparenthesized-ternary.jsp", (
        '<%\n'
        '    if (!bearerKeyMatches(request)\n'
        '            && !(isGatekept(session)\n'
        '                 && (flag ? checkA(request) && checkB(request)\n'
        '                          : checkC(request) || checkD(request)))) {\n'
        '        response.sendError(403);\n'
        '        return;\n'
        '    }\n'
        '%>\n'))
    assert row["access_doors"] == ["bearer", "keycard"]
    assert row["doors_partial"] is True
    assert len(row["access_refinements"]) == 1


# ===========================================================================
# The qualifier-OR cartesian product is capped -- a pathological
# source with several multi-way qualifier ORs degrades to the partial
# posture (truncate, partial) rather than exploding into dozens of
# useless door combos.
# ===========================================================================

def test_minor_qualifier_or_cartesian_product_is_capped(tmp_path):
    """A POSITIVE OR shape `(q1Ok(..) || q1bOk(..))` never reaches
    _finalize_qualifier_combinations at all (a
    positive OR-piece is checked ONLY for a base call or a bearer_idiom
    bare identifier, never a qualifier match -- it is marked
    unclassifiable, never exercising the cap code path).
    The qualifier-level OR's own shape is an ALL-NEGATED nested AND-group,
    `(!q1Ok(..) && !q1bOk(..))`, meaning "q1 OR q1b admits" -- THAT is
    what `_finalize_qualifier_combinations` actually consumes. Four such
    groups (2 alternatives each) inside the SAME base's own door group
    -- keycard AND-ed alongside all four -- gives 2^4=16 combinations,
    exceeding the cap of 8."""
    cfg = ScanConfig(
        access_gates=[{"label": "keycard", "negated_call": "isGatekept"}],
        qualifiers=[
            {"tag": "q1", "call": "q1Ok("}, {"tag": "q1b", "call": "q1bOk("},
            {"tag": "q2", "call": "q2Ok("}, {"tag": "q2b", "call": "q2bOk("},
            {"tag": "q3", "call": "q3Ok("}, {"tag": "q3b", "call": "q3bOk("},
            {"tag": "q4", "call": "q4Ok("}, {"tag": "q4b", "call": "q4bOk("},
        ])
    root = tmp_path / "repo"
    root.mkdir()
    (root / "combo-explosion.jsp").write_text(
        '<%\n'
        '    if (!(isGatekept(session)\n'
        '            && (!q1Ok(request) && !q1bOk(request))\n'
        '            && (!q2Ok(request) && !q2bOk(request))\n'
        '            && (!q3Ok(request) && !q3bOk(request))\n'
        '            && (!q4Ok(request) && !q4bOk(request)))) {\n'
        '        response.sendError(403);\n'
        '        return;\n'
        '    }\n'
        '%>\n', encoding="utf-8")
    row = _by_uid(_plane(root, cfg))["combo-explosion.jsp"]
    assert len(row["access_doors"]) == 8
    assert all(d.startswith("keycard+") for d in row["access_doors"])
    assert row["doors_partial"] is True
    assert any("truncated to 8" in r for r in row["access_refinements"])


# ===========================================================================
# The fail-closed
# escalation fires on ANY hard refusal in the branch -- sendError/setStatus
# with 401, 403 OR 404, or a sendRedirect -- and an unconfigured call in
# negated position with such a refusal IS the unclassifiable case.
# ===========================================================================

def test_f1_unknown_call_with_404_refusal_escalates_to_unverified(tmp_path):
    """404 is a common deliberate obscurity idiom (a refusal that
    reads as "not found" rather than "forbidden"; gates do refuse
    this way) -- an unconfigured call refusing with 404 must escalate,
    the same as 401/403."""
    row = _row(tmp_path, "unknown-404.jsp", (
        '<%\n'
        '    if (!someUnknownCheck(request)) {\n'
        '        response.sendError(404);\n'
        '        return;\n'
        '    }\n'
        '%>\n'))
    assert row["access_gate"] == "unverified"
    assert row["access_doors"] == []
    assert row["doors_partial"] is True
    assert any("someUnknownCheck" in r for r in row["access_refinements"])


def test_f1_unknown_call_with_403_refusal_escalates_to_unverified(tmp_path):
    """There is no vocabulary-gap carve-out -- an unconfigured call in
    negated position, refusing with a hard 403, is the unclassifiable
    case, not a benign vocabulary gap."""
    row = _row(tmp_path, "unknown-403.jsp", (
        '<%\n'
        '    if (!someUnknownCheck(request)) {\n'
        '        response.sendError(403, "this check is not on file");\n'
        '        return;\n'
        '    }\n'
        '%>\n'))
    assert row["access_gate"] == "unverified"
    assert row["doors_partial"] is True
    assert any("someUnknownCheck" in r for r in row["access_refinements"])


def test_f1_unknown_call_with_send_redirect_escalates_to_unverified(tmp_path):
    """A login-redirect refusal is a hard marker too -- an unconfigured
    call refusing this way must also escalate."""
    row = _row(tmp_path, "unknown-redirect.jsp", (
        '<%\n'
        '    if (!someUnknownCheck(request)) {\n'
        '        response.sendRedirect("/login");\n'
        '        return;\n'
        '    }\n'
        '%>\n'))
    assert row["access_gate"] == "unverified"
    assert row["doors_partial"] is True
    assert any("someUnknownCheck" in r for r in row["access_refinements"])


def test_f1_the_30s_exact_shape_with_404_stays_keycard(tmp_path):
    """The counter-proof: a CONFIGURED call refusing with 404 (the common
    gated-page shape) classifies normally -- 404's inclusion
    in the hard-refusal check never interferes with ordinary, successful
    classification (that path never even consults the hard-refusal
    check at all)."""
    row = _row(tmp_path, "known-404.jsp", (
        '<%\n'
        '    if (!isGatekept(session)) {\n'
        '        response.sendError(404, "nothing filed at this address");\n'
        '        return;\n'
        '    }\n'
        '%>\n'))
    assert row["access_gate"] == "keycard"
    assert row["access_doors"] == ["keycard"]
    assert row["doors_partial"] is False


# ===========================================================================
# Entry-gate
# decomposition AND the unverified escalation are scoped to the JSP/Java
# namespace at the FILE-PLANE level -- a plain non-Java file never enters
# _resolve_pattern_doors and carries no access_gate/access_doors/
# doors_partial/access_refinements keys at all. `internal` stays
# language-agnostic (a reachability fact, not a JSP-specific gate shape).
# ===========================================================================

def test_f3_non_java_file_never_escalates_and_keeps_the_universal_default(tmp_path):
    """The exact shape that would flood the inventory without this scoping (`if
    (!window.someGlobal) return;`, no server-side refusal at all) --
    but in a PLAIN .js FILE. Two
    deliberate tests depend on this (test_m5_non_jsp_unit_with_a_
    genuinely_matched_gate_rule_still_shows_it, test_where_it_lives_
    fold_shows_group_family_route_gate_routedness): access_gate stays
    UNIVERSAL (the harmless "public" default) -- the scoping
    prevents the flood by making sure the pattern decomposer never even
    RUNS on this file, so `doors_partial` can never wrongly become True
    and `access_gate` can never wrongly escalate to "unverified"."""
    row = _row(tmp_path, "ordinary.js", (
        'function check(x) {\n'
        '    if (!window.someGlobal) {\n'
        '        return;\n'
        '    }\n'
        '}\n'))
    assert row["access_gate"] == "public"
    assert row["access_doors"] == []
    assert row["access_refinements"] == []
    assert row["doors_partial"] is False


def test_f3_non_java_file_with_a_genuine_contains_match_still_shows_it(tmp_path):
    """The universal, config-not-code side of the SAME scoping: a
    customer's own `contains:` rule can legitimately match inside ANY
    file's content (test_review_fixpass.py's own test_m5_non_jsp_unit_
    with_a_genuinely_matched_gate_rule_still_shows_it, at the codelib
    export layer -- this is the SAME fact proven directly at the
    symbols.py file-plane level). A genuine match on a .py file must
    still surface the real label, never suppressed by the JSP/Java
    namespace scoping (which governs the PATTERN DECOMPOSER only)."""
    cfg = ScanConfig()
    cfg.access_gates = [{"label": "bearer", "contains": "SIGNER_PHRASE"}]
    root = tmp_path / "repo"
    root.mkdir()
    (root / "cron.py").write_text("SIGNER_PHRASE = 1\n", encoding="utf-8")
    row = _by_uid(_plane(root, cfg))["cron.py"]
    assert row["access_gate"] == "bearer"
    assert row["doors_partial"] is False


def test_f3_internal_stays_language_agnostic_for_a_python_file(tmp_path):
    """An `sidecar/tool.py` file IS internal (a reachability fact)
    -- this stays true and stays
    reported REGARDLESS of language; only the JSP-specific DECOMPOSITION
    (and the unverified escalation) is scoped to Java/JSP."""
    root = tmp_path / "repo"
    root.mkdir()
    (root / "app").mkdir()
    (root / "app" / "index.jsp").write_text("<%! %>\n", encoding="utf-8")
    (root / "sidecar").mkdir()
    (root / "sidecar" / "tool.py").write_text(
        "def main():\n    pass\n", encoding="utf-8")
    cfg = ScanConfig()
    cfg.webroot = "app"
    row = _by_uid(_plane(root, cfg))["sidecar/tool.py"]
    assert row["routedness"] == "internal"
    assert row["access_gate"] == "internal"
    assert row["access_doors"] == []
    assert row["doors_partial"] is False


# ===========================================================================
# A legacy
# `contains:` marker that resolves a label, with no doors from the
# decomposer, never ships an empty, unexplained door list.
# ===========================================================================

def test_f4_contains_marker_match_ships_a_named_door_and_a_marker_refinement(tmp_path):
    """The exact counter-example: a comparison the
    decomposer might NOT parse as an entry-gate shape, needing the
    legacy `contains:` doorless-fallback to name "session" via plain
    substring matching (with a "matched by marker, not by entry-gate
    shape" refinement and doors_partial true, since the decomposer's own
    attempt would have failed).

    The decomposer's needle-matching machinery
    (_classify_leaf_term's own contains: check, able to see a
    needle that embeds its own string literal via the value-preserving
    text) classifies THIS term directly, inside the decomposer
    itself, with no fallback needed at all: doors=["session"],
    doors_partial FALSE (nothing was left unclassified -- there is
    nothing left for a "matched by marker" refinement to explain), no
    refinements at all. Must still NOT ship `doors: []` with the fact
    buried -- but the
    honest doors_partial answer is False, not True."""
    cfg = ScanConfig(
        access_gates=_DOOR_CFG.access_gates + [
            {"label": "session", "contains": 'session.getAttribute("panelAccessId")'}],
        qualifiers=_DOOR_CFG.qualifiers)
    root = tmp_path / "repo"
    root.mkdir()
    (root / "admin-marker.jsp").write_text(
        '<%\n'
        '    if (!(session.getAttribute("panelAccessId") != null)) {\n'
        '        response.sendError(403);\n'
        '        return;\n'
        '    }\n'
        '%>\n', encoding="utf-8")
    row = _by_uid(_plane(root, cfg))["admin-marker.jsp"]
    assert row["access_gate"] == "session"
    assert row["access_doors"] == ["session"]
    assert row["doors_partial"] is False
    assert row["access_refinements"] == []


# ===========================================================================
# A JDBC
# ResultSet "record not found" idiom (`!spotRows.next()`) must not escalate to
# unverified -- request-shape/resource-existence validation, never an
# access-control decision, the same class of check as the standalone
# method-literal exclusion.
# ===========================================================================

def test_resultset_next_record_not_found_never_escalates(tmp_path):
    """The row-lookup
    shape: `if (!spotRows.next()) { response.sendError(404, "..."); return;
    }` -- a database lookup that found no row, refusing with 404. This
    is resource-existence validation, never who-may-access, and must
    never escalate regardless of the receiver variable's own name."""
    row = _row(tmp_path, "record-lookup.jsp", (
        '<%\n'
        '    if (!spotRows.next()) {\n'
        '        response.sendError(404, "spot " + spotId + " is not in the atlas");\n'
        '        return;\n'
        '    }\n'
        '%>\n'))
    assert row["access_gate"] == "public"
    assert row["access_doors"] == []
    assert row["doors_partial"] is False


def test_resultset_next_with_a_differently_named_receiver_never_escalates(tmp_path):
    """Same idiom, a differently-named receiver (api/refine-file-
    placement.jsp's `__cu.next()`) -- the exclusion is by
    METHOD NAME (`.next()`), never tied to one specific variable
    spelling."""
    row = _row(tmp_path, "record-lookup-2.jsp", (
        '<%\n'
        '    if (!__cu.next()) {\n'
        '        response.sendError(404, "not found");\n'
        '        return;\n'
        '    }\n'
        '%>\n'))
    assert row["access_gate"] == "public"
    assert row["doors_partial"] is False


# ===========================================================================
# Named servlet status constants are the same hard
# refusals as their digits.
# ===========================================================================

def test_w4c_named_sc_forbidden_constant_escalates_to_unverified(tmp_path):
    row = _row(tmp_path, "sc-forbidden.jsp", (
        '<%\n'
        '    if (!someUnknownCheck(request)) {\n'
        '        response.setStatus(HttpServletResponse.SC_FORBIDDEN);\n'
        '        return;\n'
        '    }\n'
        '%>\n'))
    assert row["access_gate"] == "unverified"
    assert row["doors_partial"] is True


def test_w4c_named_sc_unauthorized_fully_qualified_prefix_escalates(tmp_path):
    row = _row(tmp_path, "sc-unauthorized.jsp", (
        '<%\n'
        '    if (!someUnknownCheck(request)) {\n'
        '        checkNotes.add("unknown check refused");\n'
        '        response.sendError(javax.servlet.http.HttpServletResponse.SC_UNAUTHORIZED,\n'
        '                "the check above is not on file");\n'
        '        return;\n'
        '    }\n'
        '%>\n'))
    assert row["access_gate"] == "unverified"
    assert row["doors_partial"] is True


def test_w4c_named_sc_not_found_bare_no_prefix_escalates(tmp_path):
    row = _row(tmp_path, "sc-notfound.jsp", (
        '<%\n'
        '    if (!someUnknownCheck(request)) {\n'
        '        setStatus(SC_NOT_FOUND);\n'
        '        return;\n'
        '    }\n'
        '%>\n'))
    assert row["access_gate"] == "unverified"
    assert row["doors_partial"] is True


# ===========================================================================
# ANY sendRedirect( in the refusal branch is a hard
# refusal, not only one targeting "login".
# ===========================================================================

def test_w4d_any_send_redirect_target_escalates_to_unverified(tmp_path):
    row = _row(tmp_path, "redirect-home.jsp", (
        '<%\n'
        '    if (!someUnknownCheck(request)) {\n'
        '        String atlasHome = request.getContextPath() + "/atlas/";\n'
        '        response.sendRedirect(atlasHome);\n'
        '        return;\n'
        '    }\n'
        '%>\n'))
    assert row["access_gate"] == "unverified"
    assert row["doors_partial"] is True


# ===========================================================================
# The POSITIVE (admitting) form of a gate
# condition is decomposed on top-level `||` FIRST into alternatives, THEN
# each alternative on `&&` into conjuncts -- Java precedence (`&&` binds
# tighter than `||`), never the reverse. Named A/B/C generic shapes mapped
# onto _DOOR_CFG's own real credential/qualifier vocabulary.
# ===========================================================================

def test_w4a_a_or_b_and_c_splits_or_first(tmp_path):
    """`A || B && C` -- alternative A alone, alternative B+C together
    (never `(A || B) && C`, which precedence forbids here)."""
    row = _row(tmp_path, "w4a-or-and.jsp", (
        '<%\n'
        '    if (!(isGatekept(session) || isAdminSession(session) && bearerKeyMatches(request))) {\n'
        '        response.sendError(403, "a desk sign-in, or an admin with the key");\n'
        '        return;\n'
        '    }\n'
        '%>\n'))
    assert row["access_doors"] == ["keycard", "admin-session+bearer"]
    assert row["access_gate"] == "keycard"
    assert row["doors_partial"] is False


def test_w4a_paren_a_or_b_and_c_distributes(tmp_path):
    """`(A || B) && C` -- explicit parens force C to distribute over
    BOTH alternatives: A+C, B+C."""
    row = _row(tmp_path, "w4a-paren-or-and.jsp", (
        '<%\n'
        '    if (!((isGatekept(session) || isAdminSession(session)) && refererIsLocal(request))) {\n'
        '        response.setStatus(401);\n'
        '        parenNotes.add("refused");\n'
        '        return;\n'
        '    }\n'
        '%>\n'))
    assert row["access_doors"] == ["keycard+origin", "admin-session+origin"]
    assert row["doors_partial"] is False


def test_w4a_not_a_and_not_b_is_two_alternatives(tmp_path):
    """`!A && !B` (De Morgan of the ADMITTING `A || B`) -- two SEPARATE
    doors, one per alternative."""
    row = _row(tmp_path, "w4a-deny-and.jsp", (
        '<%\n'
        '    if (!bearerKeyMatches(request) && !isAdminSession(session)) {\n'
        '        response.sendError(403, "the key, or an admin sign-in");\n'
        '        return;\n'
        '    }\n'
        '%>\n'))
    assert row["access_doors"] == ["bearer", "admin-session"]
    assert row["access_gate"] == "bearer"


def test_w4a_not_paren_a_and_b_is_one_conjunctive_door(tmp_path):
    """`!(A && B)` (De Morgan of the ADMITTING `A && B`) -- ONE
    conjunctive door, never two."""
    row = _row(tmp_path, "w4a-deny-paren-and.jsp", (
        '<%\n'
        '    if (!(isGatekept(session) && bearerKeyMatches(request))) {\n'
        '        response.sendError(401, "a desk sign-in and the key, both");\n'
        '        return;\n'
        '    }\n'
        '%>\n'))
    assert row["access_doors"] == ["keycard+bearer"]


def test_w4a_not_a_or_not_b_is_the_same_one_conjunctive_door(tmp_path):
    """`!A || !B` -- the SAME single conjunctive door as `!(A && B)`
    above (De Morgan again, spelled with the OR instead of the negated
    AND) -- the one shape a crude splitter gets backwards."""
    row = _row(tmp_path, "w4a-deny-or.jsp", (
        '<%\n'
        '    if (!isGatekept(session) || !isAdminSession(session)) {\n'
        '        response.sendError(401, "desk admins only");\n'
        '        return;\n'
        '    }\n'
        '%>\n'))
    assert row["access_doors"] == ["keycard+admin-session"]


def test_w4a_repro1_nested_or_with_unclassifiable_first_alternative(tmp_path):
    """A nested OR whose first alternative is unclassifiable:
    `!(unknownFlag ||
    isGatekept(session))` -- the primary INLINE path (no boolean-
    assignment wrapper at all) must ALSO receive the positional rule:
    the first OR-alternative (unknownFlag) is unclassifiable, forcing
    the legacy label to unverified even though the second alternative
    (keycard) still contributes its own door."""
    row = _row(tmp_path, "w4a-repro1.jsp", (
        '<%\n'                                                       # L1
        '    if (!(unknownFlag || isGatekept(session))) {\n'         # L2
        '        response.sendError(403);\n'
        '        return;\n'
        '    }\n'
        '%>\n'))
    assert row["access_doors"] == ["keycard"]
    assert row["access_gate"] == "unverified"
    assert row["doors_partial"] is True
    assert row["access_refinements"] == [
        'an alternative entry branch at L2 (`unknownFlag`) this reader '
        'could not classify as a door -- the door list is partial']


def test_w4a_nested_u_or_w_and_q(tmp_path):
    """The explicitly-named nested shape `(u || W) && Q` with u
    unclassifiable: gate unverified, doors [W+Q], partial."""
    row = _row(tmp_path, "w4a-nested-u-or-w-and-q.jsp", (
        '<%\n'                                                                 # L1
        '    if (!((unknownFlag || isGatekept(session)) && refererIsLocal(request))) {\n'  # L2
        '        response.sendError(403, "the nested door stays shut");\n'
        '        return;\n'
        '    }\n'
        '%>\n'))
    assert row["access_doors"] == ["keycard+origin"]
    assert row["access_gate"] == "unverified"
    assert row["doors_partial"] is True


def test_w4a_repro2_bearer_or_comparison_or_keycard_and_origin(tmp_path):
    """A bearer OR a parenthesised comparison-or-keycard AND origin:
    `boolean a = bearerKeyMatches(
    request) || (session.getAttribute("panelAccessId") != null ||
    isGatekept(session)) && refererIsLocal(request); if (!a) {...}` --
    top-level OR splits into TWO alternatives (bearer alone; the
    parenthesised OR AND-ed with origin), never mis-combining bearer
    with the origin qualifier. First alternative (bearer) is fully
    classifiable, so the legacy label stays trusted."""
    row = _row(tmp_path, "w4a-repro2.jsp", (
        '<%\n'                                                                  # L1
        '    boolean a = bearerKeyMatches(request) || (session.getAttribute("panelAccessId") != null\n'  # L2
        '            || isGatekept(session)) && refererIsLocal(request);\n'
        '    if (!a) {\n'
        '        response.setStatus(403);\n'
        '        return;\n'
        '    }\n'
        '%>\n'))
    assert row["access_doors"] == ["bearer", "keycard+origin"]
    assert row["access_gate"] == "bearer"
    assert row["doors_partial"] is True
    assert any("panelAccessId" in r for r in row["access_refinements"])


def test_w4a_flatten_shape_with_explicit_parens(tmp_path):
    """The flatten shape, explicit parens, with the FULL
    origin+csrf qualifier pair -- must still give [bearer,
    keycard+origin+csrf], partial."""
    row = _row(tmp_path, "w4a-flatten-explicit-parens.jsp", (
        '<%\n'
        '    boolean a = bearerKeyMatches(request) || (session.getAttribute("panelAccessId") != null\n'
        '            || isGatekept(session)) && refererIsLocal(request) && guardForm(request, session);\n'
        '    if (!a) {\n'
        '        response.setStatus(403);\n'
        '        return;\n'
        '    }\n'
        '%>\n'))
    assert row["access_doors"] == ["bearer", "keycard+origin+csrf"]
    assert row["access_gate"] == "bearer"
    assert row["doors_partial"] is True


# ===========================================================================
# The method-literal
# exclusion is ANCHORED -- it applies only when a term IS SOLELY the
# method comparison. Inside a compound, the method literal becomes that
# alternative's own +post qualifier and every OTHER conjunct is judged on
# its own merits; it can never launder an unrelated unknown call to public.
# ===========================================================================

def test_w4b_and_form_method_literal_never_launders_a_compound(tmp_path):
    """`!("POST".equals(request.getMethod()) && someUnknown(request))`
    -- an unanchored `.search()` would let the
    method-literal shape exempt the WHOLE compound; someUnknown is
    judged on its own and correctly escalates."""
    row = _row(tmp_path, "w4b-and-form.jsp", (
        '<%\n'                                                    # L1
        '    if (!("POST".equals(request.getMethod()) && someUnknown(request))) {\n'  # L2
        '        response.setStatus(403);\n'
        '        return;\n'
        '    }\n'
        '%>\n'))
    assert row["access_gate"] == "unverified"
    assert row["doors_partial"] is True
    assert any("someUnknown" in r for r in row["access_refinements"])


def test_w4b_or_form_method_literal_never_launders_a_compound(tmp_path):
    """`!"POST".equals(...) || !someUnknown(intakeForm)`
    -- the OR-spelled equivalent of the same compound, the method
    comparison first (needs the top-level `||` split to even reach the
    second conjunct; a method-literal test anchored only at the start of
    the condition would exempt the whole of it)."""
    row = _row(tmp_path, "w4b-or-form.jsp", (
        '<%  // writes only reach the lead intake\n'
        '    if (!"POST".equals(request.getMethod()) /* then the form */ || !someUnknown(intakeForm)) {\n'
        '        intakeLog.refuse(intakeForm);\n'
        '        response.sendError(403, "lead intake refused");\n'
        '        return;\n'
        '    }\n'
        '%>\n'))
    assert row["access_gate"] == "unverified"
    assert row["doors_partial"] is True
    assert any("someUnknown" in r for r in row["access_refinements"])


# ===========================================================================
# A configured-QUALIFIER-only gate (origin/csrf --
# never the method-literal "post" tag, which keeps its own standalone
# method-guard exemption) is a public+<q> door: NOT partial, no refinement.
# An unconfigured sibling at the same level still escalates normally.
# ===========================================================================

def test_w4e_qualifier_only_origin_is_public_plus_origin(tmp_path):
    row = _row(tmp_path, "w4e-origin-only.jsp", (
        '<%\n'
        '    if (!refererIsLocal(request)) {\n'
        '        response.sendError(403, "same-site requests only");\n'
        '        return;\n'
        '    }\n'
        '%>\n'))
    assert row["access_doors"] == ["public+origin"]
    assert row["access_gate"] == "public"
    assert row["doors_partial"] is False
    assert row["access_refinements"] == []


def test_w4e_qualifier_only_csrf_is_public_plus_csrf(tmp_path):
    row = _row(tmp_path, "w4e-csrf-only.jsp", (
        '<%\n'
        '    if (!guardForm(session)) {\n'
        '        response.setStatus(403);\n'
        '        formNotes.add("stale form");\n'
        '        return;\n'
        '    }\n'
        '%>\n'))
    assert row["access_doors"] == ["public+csrf"]
    assert row["access_gate"] == "public"
    assert row["doors_partial"] is False


def test_w4e_both_qualifiers_sequential_ifs_fold_in_declaration_order(tmp_path):
    """Two SEPARATE, sequential qualifier-only ifs, no base credential
    anywhere in the unit -- both fold onto the SAME public door, in
    declaration order."""
    row = _row(tmp_path, "w4e-both-sequential.jsp", (
        '<%\n'
        '    if (!refererIsLocal(request)) {\n'
        '        response.sendError(403, "cross-site post");\n'
        '        return;\n'
        '    }\n'
        '    if (!guardForm(postedForm)) {\n'
        '        response.setStatus(403);\n'
        '        return;\n'
        '    }\n'
        '%>\n'))
    assert row["access_doors"] == ["public+origin+csrf"]
    assert row["access_gate"] == "public"
    assert row["doors_partial"] is False


def test_w4e_both_qualifiers_one_combined_condition(tmp_path):
    """The same pair spelled as ONE `!(A && B)` condition instead of
    two sequential ifs -- same combined result."""
    row = _row(tmp_path, "w4e-both-combined.jsp", (
        '<%\n'
        '    if (!(refererIsLocal(request) && guardForm(formToken))) {\n'
        '        response.sendError(403, "form and origin are both checked");\n'
        '        return;\n'
        '    }\n'
        '%>\n'))
    assert row["access_doors"] == ["public+origin+csrf"]
    assert row["access_gate"] == "public"


def test_w4e_unconfigured_sibling_still_escalates(tmp_path):
    """A configured qualifier ALONGSIDE an unconfigured call at the same
    level must never be papered over as public -- the unconfigured
    sibling still forces unverified/partial."""
    row = _row(tmp_path, "w4e-unconfigured-sibling.jsp", (
        '<%\n'
        '    if (!(refererIsLocal(request) && someUnknown(request))) {\n'
        '        response.setStatus(403);\n'
        '        return;\n'
        '    }\n'
        '%>\n'))
    assert row["access_doors"] == []
    assert row["access_gate"] == "unverified"
    assert row["doors_partial"] is True


def test_w4e_standalone_method_guard_stays_exempt(tmp_path):
    """Regression guard: the standalone method-guard exemption is UNCHANGED by
    the qualifier-only gate -- a standalone method-literal guard, with nothing else in the
    unit, still carries NO door at all (never "public+post")."""
    row = _row(tmp_path, "w4e-standalone-guard.jsp", (
        '<%\n'
        '    // a write is the only way into the signup desk\n'
        '    if (!"POST".equals(request.getMethod()) /* no signup by link */) {\n'
        '        signupNotes.add("wrong verb");\n'
        '        response.setStatus(403);\n'
        '        return;\n'
        '    }\n'
        '%>\n'))
    assert row["access_doors"] == []
    assert row["access_gate"] == "public"
    assert row["doors_partial"] is False


# ===========================================================================
# A negated call to a helper DECLARED IN THE SAME
# UNIT is classified by its body. Boolean variables ride the same path;
# assignment tracking covers every `<name> = <expr>;`, not only the
# declaring statement.
# ===========================================================================

def test_w4f_local_helper_classified_by_bearer_body(tmp_path):
    """A local-helper idiom: a static boolean
    helper, declared in the SAME unit, whose body carries the bearer
    idiom (a key header + env secret + constant-time compare)."""
    cfg = ScanConfig(
        access_gates=_DOOR_CFG.access_gates,
        qualifiers=_DOOR_CFG.qualifiers,
        bearer_idiom=_BEARER_IDIOM_CFG)
    root = tmp_path / "repo"
    root.mkdir()
    (root / "local-helper-bearer.jsp").write_text(
        '<%!\n'
        '    static boolean hvPassCardOk(HttpServletRequest nodeCall) {\n'
        '        String nodePhrase = System.getenv("SIGNER_PHRASE");\n'
        '        String card = nodeCall.getHeader("X-Signer-Key");\n'
        '        return nodePhrase != null && card != null && MessageDigest.isEqual(\n'
        '                card.getBytes(UTF_8), ("Token " + nodePhrase).getBytes(UTF_8));\n'
        '    }\n'
        '%>\n'
        '<%\n'
        '    if (!hvPassCardOk(request)) {\n'
        '        response.setStatus(401);\n'
        '        nodeHealth.markUnread();\n'
        '        return;\n'
        '    }\n'
        '%>\n', encoding="utf-8")
    row = _by_uid(_plane(root, cfg))["local-helper-bearer.jsp"]
    assert row["access_doors"] == ["bearer"]
    assert row["access_gate"] == "bearer"
    assert row["doors_partial"] is False


def test_w4f_local_helper_classified_by_configured_negated_call(tmp_path):
    """A local helper whose body contains a call already matching a
    CONFIGURED negated_call rule -- classified via that rule's own
    label, one level of chaining."""
    row = _row(tmp_path, "w4f-local-configured.jsp", (
        '<%!\n'
        '    private static boolean isLocalHost(HttpServletRequest req) {\n'
        '        return isGatekept(null);\n'
        '    }\n'
        '%>\n'
        '<%\n'
        '    if (!isLocalHost(request)) {\n'
        '        response.setStatus(401);\n'
        '        return;\n'
        '    }\n'
        '%>\n'))
    assert row["access_doors"] == ["keycard"]
    assert row["access_gate"] == "keycard"


def test_w4f_local_helper_no_recognisable_door_extends_refinement_wording(tmp_path):
    """`fromLoopback(addr)` -- a local helper whose body carries no
    recognisable door at all: stays unverified, but the refinement
    names it as declared locally, not just "could not classify"."""
    row = _row(tmp_path, "w4f-fromLoopback.jsp", (
        '<%!\n'                                                       # L1
        '    static boolean fromLoopback(String addr) {\n'           # L2
        '        return addr != null && addr.startsWith("127.");\n'
        '    }\n'
        '%>\n'
        '<%\n'
        '    if (!fromLoopback(request.getRemoteAddr())) {\n'         # L7
        '        loopbackLog.countRefusal();\n'
        '        response.sendError(401, "loopback callers only");\n'
        '        return;\n'
        '    }\n'
        '%>\n'))
    assert row["access_doors"] == []
    assert row["access_gate"] == "unverified"
    assert row["doors_partial"] is True
    assert row["access_refinements"] == [
        'an alternative entry branch at L7 (`fromLoopback(request.getRemoteAddr())`) '
        'declared locally at L2; its body carries no recognisable door -- '
        'the door list is partial']


def test_w4f_undeclared_helper_across_includes_stays_unverified(tmp_path):
    """The SAME call name, but with NO local declaration in this unit at
    all (the real declaration lives in an include) -- helper classification is
    bounded to one level, same file only; an undeclared helper stays
    unverified."""
    row = _row(tmp_path, "w4f-undeclared.jsp", (
        '<%\n'
        '    if (!isLocalHost(request)) {\n'
        '        response.setStatus(401);\n'
        '        return;\n'
        '    }\n'
        '%>\n'))
    assert row["access_doors"] == []
    assert row["access_gate"] == "unverified"
    assert row["doors_partial"] is True
    assert row["access_refinements"] == [
        'an alternative entry branch at L2 (`isLocalHost(request)`) this '
        'reader could not classify as a door -- the door list is partial']


def test_w4f_boolean_variable_rides_the_same_path(tmp_path):
    """A boolean-variable shape: `boolean isSigned =
    signatureHolds(request);` (a locally-declared helper's return value,
    assigned once) `if (!isSigned && !isGatekept(session)) {403}` --
    isSigned rides the SAME classification path as a directly-called
    helper, producing a real second door rather than staying
    unverified."""
    cfg = ScanConfig(
        access_gates=_DOOR_CFG.access_gates,
        qualifiers=_DOOR_CFG.qualifiers,
        bearer_idiom=_BEARER_IDIOM_CFG)
    root = tmp_path / "repo"
    root.mkdir()
    (root / "boolean-variable.jsp").write_text(
        '<%!\n'
        '    static boolean signatureHolds(HttpServletRequest sigilCall) {\n'
        '        String signPhrase = System.getenv("SIGNER_PHRASE");\n'
        '        String signHeader = sigilCall.getHeader("X-Signer-Key");\n'
        '        return signPhrase != null && signHeader != null\n'
        '                && MessageDigest.isEqual(signHeader.getBytes(),\n'
        '                                         ("Token " + signPhrase).getBytes());\n'
        '    }\n'
        '%>\n'
        '<%\n'
        '    boolean isSigned = signatureHolds(request);\n'
        '    if (!isSigned && !isGatekept(session)) {\n'
        '        response.sendError(403, "unsigned sigil search");\n'
        '        return;\n'
        '    }\n'
        '%>\n', encoding="utf-8")
    row = _by_uid(_plane(root, cfg))["boolean-variable.jsp"]
    assert row["access_doors"] == ["bearer", "keycard"]
    assert row["access_gate"] == "bearer"
    assert row["doors_partial"] is False


def test_w4f_try_block_assignment_not_at_the_declaration(tmp_path):
    """A try-block shape: `boolean briefKeyValid = false;`
    declared plainly, then reassigned INSIDE a try block (not at the
    declaration itself) to a constant-time compare -- assignment
    tracking must cover EVERY `<name> = <expr>;` in the unit, not only
    the declaring statement."""
    cfg = ScanConfig(
        access_gates=_DOOR_CFG.access_gates,
        qualifiers=_DOOR_CFG.qualifiers,
        bearer_idiom=_BEARER_IDIOM_CFG)
    root = tmp_path / "repo"
    root.mkdir()
    (root / "try-assignment.jsp").write_text(
        '<%\n'
        '    boolean briefKeyValid = false;\n'
        '    try {\n'
        '        byte[] briefHeard = request.getHeader("X-Signer-Key").getBytes();\n'
        '        String briefPhrase = System.getenv("SIGNER_PHRASE");\n'
        '        briefKeyValid = MessageDigest.isEqual(briefHeard,\n'
        '                ("Token " + briefPhrase).getBytes());\n'
        '        briefAudit.heard();\n'
        '    } catch (NullPointerException noBriefHeader) {\n'
        '    }\n'
        '    if (!briefKeyValid && !isGatekept(session)) {\n'
        '        response.setStatus(403);\n'
        '        briefAudit.refused();\n'
        '        return;\n'
        '    }\n'
        '%>\n', encoding="utf-8")
    row = _by_uid(_plane(root, cfg))["try-assignment.jsp"]
    assert row["access_doors"] == ["bearer", "keycard"]
    assert row["access_gate"] == "bearer"
    assert row["doors_partial"] is False


# ===========================================================================
# A negated string-literal equality whose OTHER
# operand is request-PARAMETER-derived is value validation -- never a
# gate, never an escalation, whatever the status code. Any OTHER operand
# stays unclassifiable.
# ===========================================================================

def test_w4g_param_derived_inline_getparameter_variable(tmp_path):
    """A param-derived shape: `String edition =
    request.getParameter("edition"); if (!"print".equals(edition) &&
    !"audio".equals(edition)) { sendError(404, ...); return; }` -- public,
    not partial, no refinement."""
    row = _row(tmp_path, "w4g-param-variable.jsp", (
        '<%\n'
        '    String edition = request.getParameter("edition");\n'
        '    if (!"print".equals(edition) && !"audio".equals(edition)) {\n'
        '        response.sendError(404, "no such edition");\n'
        '        return;\n'
        '    }\n'
        '%>\n'))
    assert row["access_doors"] == []
    assert row["access_gate"] == "public"
    assert row["doors_partial"] is False
    assert row["access_refinements"] == []


def test_w4g_param_derived_direct_inline_call(tmp_path):
    """The inline form -- `request.getParameter(...)` called DIRECTLY
    as the comparison's own operand, no intermediate variable at all."""
    row = _row(tmp_path, "w4g-inline-call.jsp", (
        '<%\n'
        '    if (!"x".equals(request.getParameter("t"))) {\n'
        '        response.sendError(404);\n'
        '        return;\n'
        '    }\n'
        '%>\n'))
    assert row["access_doors"] == []
    assert row["access_gate"] == "public"
    assert row["doors_partial"] is False


def test_w4g_other_operand_stays_unclassifiable(tmp_path):
    """Negative: any OTHER operand (not request-parameter-derived) is
    NOT exempted -- still an unclassifiable
    branch."""
    row = _row(tmp_path, "w4g-other-operand.jsp", (
        '<%\n'                                            # L1
        '    String role = someUnknownSource();\n'         # L2
        '    if (!"admin".equals(role)) {\n'                # L3
        '        response.sendError(404);\n'
        '        return;\n'
        '    }\n'
        '%>\n'))
    assert row["access_doors"] == []
    assert row["access_gate"] == "unverified"
    assert row["doors_partial"] is True
    assert any('"admin".equals(role)' in r for r in row["access_refinements"])


# ===========================================================================
# Two mechanisms: a config with an "owner" contains: base
# alongside the usual keycard/bearer/qualifiers
# vocabulary.
# ===========================================================================

_W5B_CFG = ScanConfig(
    access_gates=_DOOR_CFG.access_gates + [
        {"label": "owner", "contains": "isDeskHolder("}],
    qualifiers=_DOOR_CFG.qualifiers,
)


def _w5b_row(tmp_path, filename: str, body: str):
    root = tmp_path / "repo"
    root.mkdir()
    (root / filename).write_text(body, encoding="utf-8")
    return _by_uid(_plane(root, _W5B_CFG))[filename]


def test_w5b_three_negated_ifs_exact_shape(tmp_path):
    """A three-negated-ifs shape: three sequential negated ifs,
    EVERY ONE refusing via a same-unit `refuseWith` helper (never an
    inline sendError/setStatus) whose own body only does
    `foldReply.setStatus(foldCode)` -- a PARAMETER, never a literal, so
    the helper-body scan can't see it.
    refererIsLocal's own qualifier-only if must not claim the door slot as
    'public+origin' before isGatekept's real base gets a turn, dropping
    isGatekept. The gate is gatekept."""
    row = _w5b_row(tmp_path, "three-negated-ifs.jsp", (
        '<%!\n'
        '    static void refuseWith(HttpServletResponse foldReply, int foldCode, String foldNote) {\n'
        '        foldReply.setStatus(foldCode);\n'
        '        foldLog.add(foldNote);\n'
        '    }\n'
        '%>\n'
        '<%\n'
        '    if (/* fold writes only */ !"POST".equals(request.getMethod())) { refuseWith(response, 405, "fold by post"); return; }\n'
        '    if (!refererIsLocal(foldPage))   { refuseWith(response, 403, "fold from this site"); return; }\n'
        '    if (!isGatekept(session))         { refuseWith(response, 401, "fold needs a gatekeeper"); return; }\n'
        '%>\n'))
    assert row["access_gate"] == "keycard"
    assert row["access_doors"] == ["keycard+origin"]
    assert row["doors_partial"] is False


def test_w5b_helper_mediated_refusal_hard_status_in_helper_body(tmp_path):
    """Helper-body scan: a same-unit-declared helper whose OWN body carries a
    LITERAL hard-refusal status (`setStatus(403)`, baked in, never
    a parameter) is itself a hard refusal -- an otherwise-unclassifiable
    refusing branch that refuses only through this helper must still
    escalate to unverified, never silently default to public."""
    row = _w5b_row(tmp_path, "helper-mediated.jsp", (
        '<%!\n'
        '    public static void refuseOutright(HttpServletResponse mediatedReply) {\n'
        '        mediatedReply.setStatus(403);\n'
        '    }\n'
        '%>\n'
        '<%\n'
        '    if (!someUnknownCheck(mediatedForm)) {\n'
        '        refuseOutright(response);\n'
        '        return;\n'
        '    }\n'
        '%>\n'))
    assert row["access_doors"] == []
    assert row["access_gate"] == "unverified"
    assert row["doors_partial"] is True


def test_w5b_bare_int_literal_argument_refusal_idiom(tmp_path):
    """Bare integer-literal argument: a JSON-refusal idiom -- a call in the
    refusing branch carrying a bare 401/403/404 integer literal as one
    of its OWN arguments, immediately followed by `return;` -- is a
    hard refusal even though the CALLED helper's own body only does
    `setStatus(literalCode)` on a parameter (the helper-body
    scan can never see this one)."""
    row = _w5b_row(tmp_path, "bare-int-literal.jsp", (
        '<%!\n'
        '    protected static void refuseWith(HttpServletResponse literalSink,\n'
        '                                     int literalCode, String literalWhy) {\n'
        '        literalSink.setStatus(literalCode);\n'
        '    }\n'
        '%>\n'
        '<%\n'
        '    if (!someUnknownCheck(request)) {\n'
        '        refuseWith(response, 403, "no lending card");\n'
        '        return;\n'
        '    }\n'
        '%>\n'))
    assert row["access_doors"] == []
    assert row["access_gate"] == "unverified"
    assert row["doors_partial"] is True


def test_w5b_positive_refusal_exact_shape(tmp_path):
    """A positive-refusal shape: a directly-refusing POSITIVE
    comparison (`isDeskHolder(session) < 2`, never `!ADMIT`) carrying
    the configured `contains: "isDeskHolder("` needle, followed by a
    sequential guardForm guard -- sequential refusing guards CONJOIN
    (both must pass). The door is `owner+csrf`, the gate owner."""
    row = _w5b_row(tmp_path, "positive-refusal.jsp", (
        '<%!\n'
        '    static void answerRefused(HttpServletResponse kindReply, int kindCode,\n'
        '                              String kindReason) {\n'
        '        kindReply.setStatus(kindCode);\n'
        '    }\n'
        '%>\n'
        '<%\n'
        '    if (isDeskHolder(session) < 2) {\n'
        '        answerRefused(response, 403, "desk holders save kinds"); return;\n'
        '    }\n'
        '    if (!guardForm(kindForm)) {\n'
        '        answerRefused(response, 403, "stale kind form"); return;\n'
        '    }\n'
        '%>\n'))
    assert row["access_doors"] == ["owner+csrf"]
    assert row["access_gate"] == "owner"
    assert row["doors_partial"] is False


def test_w5b_needle_in_non_refusing_condition_no_door_unchanged(tmp_path):
    """Negative: a contains: needle inside a condition that does NOT
    refuse (no hard status, no return -- an ordinary positive branch
    setting a request attribute) contributes no door at all; the
    unit's real gate comes from its own separate keycard guard,
    unaffected."""
    row = _w5b_row(tmp_path, "needle-non-refusing.jsp", (
        '<%\n'
        '    if (isDeskHolder(session) >= 2) {\n'
        '        request.setAttribute("deskEditable", Boolean.TRUE);\n'
        '    }\n'
        '    if (!isGatekept(session)) {\n'
        '        response.sendError(403, "gatekeepers read this desk");\n'
        '        return;\n'
        '    }\n'
        '%>\n'))
    assert row["access_doors"] == ["keycard"]
    assert row["access_gate"] == "keycard"


def test_w5b_needle_in_comment_blanked_no_match(tmp_path):
    """Negative: a needle appearing only inside a comment is blanked
    before this reader ever sees it -- an unrelated unconfigured call
    refusing nearby stays exactly as unclassifiable as it would with no
    comment there at all."""
    row = _w5b_row(tmp_path, "needle-in-comment.jsp", (
        '<%\n'
        '    // the lending desk once asked isDeskHolder( here\n'
        '    if (!someUnknownCheck(lendingForm)) {\n'
        '        response.sendError(403, "lending desk closed");\n'
        '        return;\n'
        '    }\n'
        '%>\n'))
    assert row["access_doors"] == []
    assert row["access_gate"] == "unverified"
    assert row["doors_partial"] is True


# ===========================================================================
# Value-validation generalization: a refusing condition ALL of whose
# terms are param-derived VALUE VALIDATION -- null/empty/blank checks,
# .matches(...), .containsKey(...)/.contains(...) -- is never a gate and
# never an escalation, whatever status it refuses with.
# ===========================================================================

def test_w5a_null_check_or_containskey_on_identifier_receiver(tmp_path):
    """An identifier-receiver shape: `shelf == null ||
    !SHELF_CODES.containsKey(shelf)` -- SHELF_CODES is an ordinary config
    map, never itself checked; `shelf` is the param-derived piece."""
    row = _row(tmp_path, "identifier-receiver.jsp", (
        '<%\n'
        '    String shelf = request.getParameter("shelf");\n'
        '    if (shelf == null || !SHELF_CODES.containsKey(shelf)) {\n'
        '        response.sendError(403, "unknown shelf");\n'
        '        return;\n'
        '    }\n'
        '%>\n'))
    assert row["access_doors"] == []
    assert row["access_gate"] == "public"
    assert row["doors_partial"] is False
    assert row["access_refinements"] == []


def test_w5a_matches_regex_on_param_derived_receiver(tmp_path):
    """A regex-receiver shape: `isbn.matches("[0-9X]{10,13}")`
    -- isbn is the param-derived RECEIVER of .matches(), never a call
    argument."""
    row = _row(tmp_path, "regex-receiver.jsp", (
        '<%\n'
        '    String isbn = request.getParameter("isbn");\n'
        '    if (!isbn.matches("[0-9X]{10,13}")) {\n'
        '        response.sendError(403, "malformed isbn");\n'
        '        return;\n'
        '    }\n'
        '%>\n'))
    assert row["access_doors"] == []
    assert row["access_gate"] == "public"
    assert row["doors_partial"] is False


def test_w5a_null_check_or_containskey_on_call_receiver(tmp_path):
    """A call-receiver shape: `plot == null ||
    !gardenPlots().containsKey(plot)` -- the containsKey RECEIVER is
    itself a call (never checked); `plot` is the param-derived
    argument."""
    row = _row(tmp_path, "call-receiver.jsp", (
        '<%\n'
        '    String plot = request.getParameter("plot");\n'
        '    if (plot == null || !gardenPlots().containsKey(plot)) {\n'
        '        response.sendError(403, "no such garden plot");\n'
        '        return;\n'
        '    }\n'
        '%>\n'))
    assert row["access_doors"] == []
    assert row["access_gate"] == "public"
    assert row["doors_partial"] is False


def test_w5a_non_param_derived_operand_stays_unclassifiable(tmp_path):
    """Negative: the SAME null-check/containsKey shape, but the operand
    is NOT request-parameter-derived -- stays unclassifiable overall,
    escalating to unverified with doors_partial true.

    The OR-piece `role == null` is
    correctly routed through the SAME per-piece decomposition a
    primary branch uses -- which recognizes it as an
    ignorable NPE-guard-shaped precondition (the SAME check already
    applied uniformly to every AND-conjunct elsewhere in this engine),
    contributing nothing at all -- never a door, never flagged partial
    on its OWN, exactly its documented posture. The OTHER piece
    (`ROLE_CFG.containsKey(role)`, genuinely unclassifiable since
    `role` is not param-derived) is still named -- the escalation is
    honest, just never double-counting the null-guard as its own
    separate unclassifiable branch."""
    row = _row(tmp_path, "amount-not-param-derived.jsp", (
        '<%\n'                                                        # L1
        '    String role = someUnknownSource();\n'                     # L2
        '    if (role == null || !ROLE_CFG.containsKey(role)) {\n'     # L3
        '        response.sendError(403);\n'
        '        return;\n'
        '    }\n'
        '%>\n'))
    assert row["access_doors"] == []
    assert row["access_gate"] == "unverified"
    assert row["doors_partial"] is True
    assert any("ROLE_CFG.containsKey(role)" in r for r in row["access_refinements"])


# ===========================================================================
# Sequential
# refusing guards conjoin, and that includes base credentials -- a SECOND
# real base is never silently dropped in favor of the first alone.
# ===========================================================================

_W6_CFG = ScanConfig(
    access_gates=_W5B_CFG.access_gates + [
        {"label": "session", "contains": 'session.getAttribute("panelAccessId")'}],
    qualifiers=_DOOR_CFG.qualifiers,
)


def _w6_row(tmp_path, filename: str, body: str):
    root = tmp_path / "repo"
    root.mkdir(exist_ok=True)
    (root / filename).write_text(body, encoding="utf-8")
    return _by_uid(_plane(root, _W6_CFG))[filename]


def test_w6a_second_base_conjoins_keycard_then_owner(tmp_path):
    """`if (!isGatekept(session)) {401} if (isDeskHolder(session) < 2)
    {403}` -- BOTH must pass to admit. Door spelling: leading base
    stays first (source order), the second base appends as a suffix."""
    row = _w6_row(tmp_path, "w6a-keycard-then-owner.jsp", (
        '<%\n'
        '    if (!isGatekept(session)) { response.sendError(401); return; }\n'
        '    if (isDeskHolder(session) < 2) { response.sendError(403); return; }\n'
        '%>\n'))
    assert row["access_doors"] == ["keycard+owner"]
    assert row["access_gate"] == "keycard"
    assert row["doors_partial"] is False


def test_w6a_second_base_conjoins_owner_then_keycard(tmp_path):
    """The mirror of the above -- reversed source order flips which
    base leads, because the base written first in the source leads."""
    row = _w6_row(tmp_path, "owner-then-keycard.jsp", (
        '<%\n'
        '    if (isDeskHolder(session) < 2) { response.sendError(403); return; }\n'
        '    if (!isGatekept(session)) { response.sendError(401); return; }\n'
        '%>\n'))
    assert row["access_doors"] == ["owner+keycard"]
    assert row["access_gate"] == "owner"
    assert row["doors_partial"] is False


def test_w6a_two_sequential_contains_bases_conjoin(tmp_path):
    """Two SEQUENTIAL contains-needle bases -- isDeskHolder then a
    session.getAttribute("panelAccessId") null-guard -- conjoin the
    same way a call-shaped base does. The second needle embeds its OWN
    string literal (the exact shape that needs the value-preserving
    text as well as the conjoin)."""
    row = _w6_row(tmp_path, "w6a-two-contains.jsp", (
        '<%\n'
        '    if (isDeskHolder(session) < 2) { response.sendError(403, "desk holders first"); return; }\n'
        '    if (session.getAttribute("panelAccessId") == null) {\n'
        '        response.sendError(403, "panel badge expected");\n'
        '        return;\n'
        '    }\n'
        '%>\n'))
    assert row["access_doors"] == ["owner+session"]
    assert row["access_gate"] == "owner"
    assert row["doors_partial"] is False


def test_w6a_or_compound_needle_participates_in_de_morgan_combine(tmp_path):
    """`if (isDeskHolder(session) < 2 || !isGatekept(session)) {403}` --
    refuse if EITHER fails, i.e. admit iff BOTH succeed -- the SAME
    conjunctive door as the two-sequential-ifs shape above, spelled as
    ONE OR-compound condition instead. The needle-matched piece has no
    leading '!' of its own; it must still participate in the De Morgan
    combine alongside the negated isGatekept piece."""
    row = _w6_row(tmp_path, "w6a-or-compound.jsp", (
        '<%\n'
        '    if (isDeskHolder(session) < 2 || !isGatekept(session)) {\n'
        '        response.sendError(403, "desk holders who are gatekept");\n'
        '        return;\n'
        '    }\n'
        '%>\n'))
    assert row["access_doors"] == ["owner+keycard"]
    assert row["access_gate"] == "owner"
    assert row["doors_partial"] is False


def test_w6a_repeated_same_base_never_self_duplicates(tmp_path):
    """Regression guard: a page that
    re-checks the SAME base credential a second time (a common
    shape -- an in-page write-guard re-testing isGatekept after the
    entry gate already did) must never conjoin the base onto itself --
    "keycard+keycard" is not a real door spelling."""
    row = _w6_row(tmp_path, "w6a-repeat-same-base.jsp", (
        '<%\n'
        '    if (!isGatekept(session)) { response.sendError(401); return; }\n'
        '    if (!isGatekept(session)) { response.sendError(401); return; }\n'
        '%>\n'))
    assert row["access_doors"] == ["keycard"]
    assert row["access_gate"] == "keycard"
    assert row["doors_partial"] is False


# ===========================================================================
# Fail-closed-but-wrong: the bare 401/403/404 integer-
# literal-argument check must match a STANDALONE token, never digits
# embedded inside a longer identifier.
# ===========================================================================

def test_w6b_identifier_containing_401_never_escalates(tmp_path):
    """`refuseWith(response, errorCode401, ...)` -- errorCode401 is an
    IDENTIFIER, not the literal 401 -- must never make the branch read
    as a hard refusal; an unknown-call guard stays public."""
    row = _row(tmp_path, "w6b-identifier.jsp", (
        '<%!\n'
        '    public static void refuseWith(HttpServletResponse codeReply,\n'
        '                                  int codeValue, String codeDetail) {\n'
        '        codeReply.setStatus(codeValue);\n'
        '    }\n'
        '%>\n'
        '<%\n'
        '    int errorCode401 = 999;\n'
        '    if (!someUnknownCheck(request)) {\n'
        '        refuseWith(response, errorCode401, "named code only");\n'
        '        return;\n'
        '    }\n'
        '%>\n'))
    assert row["access_doors"] == []
    assert row["access_gate"] == "public"
    assert row["doors_partial"] is False


def test_w6b_bare_401_literal_still_escalates(tmp_path):
    """Positive: an ACTUAL bare 401 literal argument still escalates,
    unaffected by the standalone-token anchoring."""
    row = _row(tmp_path, "w6b-bare.jsp", (
        '<%!\n'
        '    static void refuseWith(HttpServletResponse bareChannel, int bareCode, String bareText) {\n'
        '        bareChannel.setStatus(bareCode);\n'
        '    }\n'
        '%>\n'
        '<%\n'
        '    if (!someUnknownCheck(barePage)) {\n'
        '        refuseWith(response, 401, "sign in to continue");\n'
        '        return;\n'
        '    }\n'
        '%>\n'))
    assert row["access_doors"] == []
    assert row["access_gate"] == "unverified"
    assert row["doors_partial"] is True


def test_w6b_e401x_and_4013_never_match(tmp_path):
    """Negative shapes: E401X (digits preceded
    AND followed by identifier characters) and 4013 (a 4-digit number,
    "401" followed by another digit) must both fail to match -- neither
    is a standalone 401/403/404 token."""
    helper = (
        '<%!\n'
        '    static void refuseWith(HttpServletResponse wireReply,\n'
        '                           int wireStatus, String wireText) {\n'
        '        wireReply.setStatus(wireStatus);\n'
        '    }\n'
        '%>\n')
    root = tmp_path / "repo"
    root.mkdir()
    (root / "w6b-e401x.jsp").write_text(
        helper + (
            '<%\n'
            '    if (!someUnknownCheck(request)) {\n'
            '        refuseWith(response, E401X, "lettered code");\n'
            '        return;\n'
            '    }\n'
            '%>\n'), encoding="utf-8")
    (root / "w6b-4013.jsp").write_text(
        helper + (
            '<%\n'
            '    if (!someUnknownCheck(wirePage)) {\n'
            '        refuseWith(response, 4013, "four digit code");\n'
            '        return;\n'
            '    }\n'
            '%>\n'), encoding="utf-8")
    by_uid = _by_uid(_plane(root, _DOOR_CFG))
    assert by_uid["w6b-e401x.jsp"]["access_gate"] == "public"
    assert by_uid["w6b-e401x.jsp"]["doors_partial"] is False
    assert by_uid["w6b-4013.jsp"]["access_gate"] == "public"
    assert by_uid["w6b-4013.jsp"]["doors_partial"] is False


# ===========================================================================
# Robustness: the nested-OR base-door cartesian product is
# capped, mirroring _finalize_qualifier_combinations' own qualifier-side cap.
# ===========================================================================

_W6C_CFG = ScanConfig(
    access_gates=[{"label": f"b{i}", "negated_call": f"isB{i}"} for i in range(1, 13)],
    qualifiers=[],
)


def test_w6c_six_or_groups_caps_at_eight_with_partial_and_refinement(tmp_path):
    """Six sibling 2-way OR groups AND-ed together -- 2**6 = 64
    mathematically-possible combinations -- caps at 8, sets
    doors_partial, and names the cap in a refinement, mirroring
    _finalize_qualifier_combinations' own qualifier-side cap exactly."""
    groups = " && ".join(f"(isB{2 * i + 1}(session) || isB{2 * i + 2}(session))" for i in range(6))
    root = tmp_path / "repo"
    root.mkdir()
    (root / "w6c-six-groups.jsp").write_text(
        '<%\n'
        f'    if (!({groups})) {{\n'
        '        response.sendError(403);\n'
        '        return;\n'
        '    }\n'
        '%>\n', encoding="utf-8")
    row = _by_uid(_plane(root, _W6C_CFG))["w6c-six-groups.jsp"]
    assert len(row["access_doors"]) <= 8
    assert row["doors_partial"] is True
    assert any("base-door OR combinations" in r for r in row["access_refinements"])


# ===========================================================================
# "Value-text is
# NEVER re-split": the "disqualifying positive conjunct" exemption
# chain must not independently re-split value_term/value_text with its own
# _condition_conjuncts/_split_top_level calls -- a string literal
# containing a literal '&&'/'||' would manufacture an EXTRA split point in the
# value-preserving text that the call-safe (blanked) one never has,
# silently misaligning every zipped (part, vpart) pair after it and
# dropping a genuine base credential entirely.
# ===========================================================================

def test_w7a_embedded_ampamp_in_string_matches_the_no_ampamp_control(tmp_path):
    """The exact AND-shape: `!isGatekept(session) &&
    !"a&&b".equals(x) && session.getAttribute("panelAccessId") == null`
    -- a re-split on the embedded '&&' inside the string literal would
    manufacture a phantom extra split in the value-preserving text,
    dropping keycard entirely (['session'], partial False).
    It must match its own control (the same shape with a plain,
    literal-free string) byte-for-byte."""
    bug = _w6_row(tmp_path, "w7a-bug-and.jsp", (
        '<%\n'
        '    if (!isGatekept(session) && !"a&&b".equals(x)\n'
        '            && session.getAttribute("panelAccessId") == null) {\n'
        '        response.sendError(403, "badge and gatekeeper first");\n'
        '        return;\n'
        '    }\n'
        '%>\n'))
    control = _w6_row(tmp_path, "w7a-control-and.jsp", (
        '<%\n'
        '    if (!isGatekept(session) && !"ab".equals(x)\n'
        '            && session.getAttribute("panelAccessId") == null) {\n'
        '        response.sendError(403, "badge and gatekeeper first");\n'
        '        return;\n'
        '    }\n'
        '%>\n'))
    assert bug["access_doors"] == ["keycard", "session"]
    assert bug["access_gate"] == "keycard"
    assert bug["doors_partial"] is True
    assert bug["access_doors"] == control["access_doors"]
    assert bug["doors_partial"] == control["doors_partial"]


def test_w7a_embedded_pipepipe_in_string_matches_the_no_pipepipe_control(tmp_path):
    """The exact OR-shape: `!"a||b".equals(x) ||
    session.getAttribute("panelAccessId") == null` -- a re-split on
    the embedded '||' inside the string literal would manufacture a phantom
    extra split, silently reading as a marker-fallback match with no
    partial flag at all. It must match its own control (a plain,
    literal-free string) -- both correctly escalate to unverified,
    partial, with a refinement naming the unclassifiable piece."""
    bug = _w6_row(tmp_path, "w7a-bug-or.jsp", (
        '<%\n'
        '    if (!"a||b".equals(x) || session.getAttribute("panelAccessId") == null) {\n'
        '        response.setStatus(403);\n'
        '        splitTrail.add("or split refused");\n'
        '        return;\n'
        '    }\n'
        '%>\n'))
    control = _w6_row(tmp_path, "w7a-control-or.jsp", (
        '<%\n'
        '    if (!"ab".equals(x) || session.getAttribute("panelAccessId") == null) {\n'
        '        response.setStatus(403);\n'
        '        splitTrail.add("or split refused");\n'
        '        return;\n'
        '    }\n'
        '%>\n'))
    assert bug["access_doors"] == ["session"]
    assert bug["access_gate"] == "unverified"
    assert bug["doors_partial"] is True
    assert any("could not classify" in r for r in bug["access_refinements"])
    assert bug["access_doors"] == control["access_doors"]
    assert bug["access_gate"] == control["access_gate"]
    assert bug["doors_partial"] == control["doors_partial"]


def test_w7a_string_containing_both_ampamp_and_pipepipe(tmp_path):
    """A single string literal carrying BOTH operators at once --
    `"a&&b||c"` -- must not manufacture ANY phantom split, in either
    direction."""
    row = _w6_row(tmp_path, "w7a-both-ops.jsp", (
        '<%\n'
        '    if (!isGatekept(session) && !"a&&b||c".equals(x)\n'
        '            && session.getAttribute("panelAccessId") == null) {\n'
        '        response.sendError(403, "no badge for either operator");\n'
        '        return;\n'
        '    }\n'
        '%>\n'))
    assert row["access_doors"] == ["keycard", "session"]
    assert row["access_gate"] == "keycard"
    assert row["doors_partial"] is True


def test_w7a_escaped_quote_inside_the_literal(tmp_path):
    """An escaped quote inside the string literal (`"a&&\\"b\\""`) must
    not confuse the offset alignment either -- the quote-blanking seam
    and the value-preserving one stay length-identical regardless."""
    row = _w6_row(tmp_path, "w7a-escaped-quote.jsp", (
        '<%\n'
        '    if (!isGatekept(session) && !"a&&\\"b\\"".equals(x)\n'
        '            && session.getAttribute("panelAccessId") == null) {\n'
        '        response.sendError(403);\n'
        '        quoteTrail.add("quoted operand refused");\n'
        '        return;\n'
        '    }\n'
        '%>\n'))
    assert row["access_doors"] == ["keycard", "session"]
    assert row["access_gate"] == "keycard"
    assert row["doors_partial"] is True




# ===========================================================================
# OR algebra across guards: a second sequential
# guard that is itself an OR of bases/needles must DISTRIBUTE across the
# doors already accumulated, never silently drop past the first guard's own
# single-door gate.
# ===========================================================================

def test_w7b_second_guard_or_of_needle_bases_distributes(tmp_path):
    """`if (!isGatekept(session)) {401} if (isDeskHolder(session) < 2
    && session.getAttribute("panelAccessId") == null) {403}` -- guard 2
    admits iff owner OR session -- must distribute across the
    accumulated keycard door, never collapse to a single alternative
    (or silently drop the second guard entirely)."""
    row = _w6_row(tmp_path, "w7b-or-of-needles.jsp", (
        '<%\n'
        '    if (!isGatekept(session)) { response.sendError(401, "gatekeeper sign-in"); return; }\n'
        '    if (isDeskHolder(session) < 2\n'
        '            && session.getAttribute("panelAccessId") == null) {\n'
        '        response.sendError(403, "desk seat or panel badge");\n'
        '        return;\n'
        '    }\n'
        '%>\n'))
    assert row["access_doors"] == ["keycard+owner", "keycard+session"]
    assert row["access_gate"] == "keycard"
    assert row["doors_partial"] is False


def test_w7b_second_guard_needle_or_call_base_distributes(tmp_path):
    """The same distribution, but the second guard's own OR mixes a
    needle-matched base (owner) with a call-shaped one (bearer) --
    `if (isDeskHolder(session) < 2 && !bearerKeyMatches(deskCall)) {403}`
    (De Morgan: AND of two DENY-shaped pieces -- owner-deny and
    bearer-deny -- is OR of the two ADMITS, the same algebra as the
    owner-OR-session test above) admits iff
    owner OR bearer."""
    row = _w6_row(tmp_path, "w7b-needle-or-call.jsp", (
        '<%\n'
        '    if (!isGatekept(session)) {\n'
        '        response.sendError(401, "token desk sign-in");\n'
        '        return;\n'
        '    }\n'
        '    if (isDeskHolder(session) < 2 && !bearerKeyMatches(deskCall)) {\n'
        '        response.sendError(403);\n'
        '        deskTrail.add("neither seat nor token");\n'
        '        return;\n'
        '    }\n'
        '%>\n'))
    assert row["access_doors"] == ["keycard+owner", "keycard+bearer"]
    assert row["access_gate"] == "keycard"
    assert row["doors_partial"] is False


def test_w7b_distribution_caps_at_eight_with_partial_and_refinement(tmp_path):
    """Distribution runs under the SAME cap the nested-OR
    cartesian has: a first guard with 2 door alternatives (`!isB1 &&
    !isB2` -- AND of negations, the standard OR-of-admits idiom every
    other quartet fixture in this file already uses) times a second
    guard's own 5-way OR-of-admits (`!isB3 && !isB4 && ... && !isB7`)
    produces 10 combinations -- capped at 8, doors_partial set,
    refinement naming the cap."""
    cfg = ScanConfig(
        access_gates=[{"label": f"b{i}", "negated_call": f"isB{i}"} for i in range(1, 8)],
        qualifiers=[])
    root = tmp_path / "repo"
    root.mkdir()
    second_guard = " && ".join(f"!isB{i}(session)" for i in range(3, 8))
    (root / "w7b-cap.jsp").write_text(
        '<%\n'
        '    if (!isB1(session) && !isB2(session)) { response.sendError(401); return; }\n'
        f'    if ({second_guard}) {{\n'
        '        response.sendError(403);\n'
        '        return;\n'
        '    }\n'
        '%>\n', encoding="utf-8")
    row = _by_uid(_plane(root, cfg))["w7b-cap.jsp"]
    assert len(row["access_doors"]) <= 8
    assert row["doors_partial"] is True
    assert any("base-door OR combinations" in r for r in row["access_refinements"])




# ===========================================================================
# The nested-OR cartesian product is normalized
# at the FINAL door-list seam -- set-spelling within a door, part-set
# dedup and absorption across the list.
# ===========================================================================

def test_w7c_nested_or_cartesian_self_and_mirror_duplication_normalizes(tmp_path):
    """`!((isGatekept(s1) || bearerKeyMatches(r1)) && (isGatekept(s2) ||
    bearerKeyMatches(r2)))` -- the raw cartesian product is
    ['keycard+keycard', 'keycard+bearer', 'bearer+keycard',
    'bearer+bearer'] -- four spellings for two real doors. Normalizes
    to ['keycard', 'bearer']: self-dedup collapses keycard+keycard
    and bearer+bearer; cross-dedup collapses the keycard+bearer /
    bearer+keycard mirror pair; absorption drops both two-part doors
    entirely since each one-part door already admits on its own."""
    row = _row(tmp_path, "w7c-self-mirror.jsp", (
        '<%\n'
        '    if (!((isGatekept(s1) || bearerKeyMatches(r1))\n'
        '            && (isGatekept(s2) || bearerKeyMatches(r2)))) {\n'
        '        response.sendError(403);\n'
        '        return;\n'
        '    }\n'
        '%>\n'))
    assert row["access_doors"] == ["keycard", "bearer"]
    assert row["access_gate"] == "keycard"
    assert row["doors_partial"] is False




# ===========================================================================
# A bare POSITIVE unknown-call refusing guard contributes
# nothing at all -- by design ("a POSITIVE
# conditional is never a gate").
# Documented here so no future change "fixes" this behavior by accident.
# ===========================================================================

def test_w7d_positive_unknown_call_guard_contributes_nothing_by_design(tmp_path):
    """`if (positiveUnknown(x)) {403}` sitting BETWEEN two real base
    guards contributes NO door and NO partial -- by design a
    POSITIVE conditional is never a gate at all (this is intended
    behavior, not a bug: the middle guard is silently
    skipped, never flagged, and the two real guards on either side
    still conjoin normally)."""
    row = _row(tmp_path, "w7d-positive-unknown.jsp", (
        '<%\n'
        '    if (!isGatekept(session)) { response.sendError(401); return; }\n'
        '    if (positiveUnknown(x)) { response.sendError(403); return; }\n'
        '    if (!bearerKeyMatches(request)) { response.sendError(401); return; }\n'
        '%>\n'))
    assert row["access_doors"] == ["keycard+bearer"]
    assert row["access_gate"] == "keycard"
    assert row["doors_partial"] is False



def test_w7b_distributed_public_alternative_never_appends_literal_public(tmp_path):
    """Regression guard: the public-alternative
    shape -- a boolean `__keyed` (a
    same-unit-declared bearer-idiom helper) gates guard 1 alongside
    keycard; guard 2 (`if (!__keyed && !refererIsLocal(registryPage))`)
    admits via bearer OR (no credential, just the origin check) --
    literally a distributed "public+origin" alternative. Conjoining
    THAT alternative's own base ("public") onto the already-real-based
    keycard door as a literal "+public" suffix is nonsensical --
    it would make this exact shape produce
    ['bearer+post', 'keycard+post+origin+public']. Instead "public"
    is the identity element on the base dimension (never appended as
    a suffix); only its own qualifier (origin) conjoins."""
    cfg = ScanConfig(
        access_gates=_DOOR_CFG.access_gates,
        qualifiers=_DOOR_CFG.qualifiers,
        bearer_idiom=_BEARER_IDIOM_CFG)
    root = tmp_path / "repo"
    root.mkdir()
    (root / "public-alternative.jsp").write_text(
        '<%!\n'
        '    static boolean registryKeyHeld(HttpServletRequest registryCall) {\n'
        '        String registryOffer = registryCall.getHeader("X-Signer-Key");\n'
        '        if (registryOffer == null) return false;\n'
        '        if (!registryOffer.startsWith("Token ")) return false;\n'
        '        String registryPhrase = System.getenv("SIGNER_PHRASE");\n'
        '        if (registryPhrase == null || registryPhrase.isBlank()) return false;\n'
        '        byte[] offerBytes = registryOffer.substring(6).getBytes(UTF_8);\n'
        '        byte[] phraseBytes = registryPhrase.strip().getBytes(UTF_8);\n'
        '        return phraseBytes.length > 0 && MessageDigest.isEqual(offerBytes, phraseBytes);\n'
        '    }\n'
        '%>\n'
        '<%\n'
        '    boolean __keyed = registryKeyHeld(request);\n'
        '    if (!__keyed && !isGatekept(session)) {\n'
        '        response.sendError(403, "registry key or gatekeeper");\n'
        '        return;\n'
        '    }\n'
        '    if (!__keyed && !refererIsLocal(registryPage)) {\n'
        '        response.setStatus(403);\n'
        '        registryTrail.add("cross-site edit");\n'
        '        return;\n'
        '    }\n'
        '    if (/* registry edits */ !"POST".equals(request.getMethod())) {\n'
        '        registryTrail.add("wrong verb");\n'
        '        response.setStatus(405);\n'
        '        return;\n'
        '    }\n'
        '%>\n', encoding="utf-8")
    row = _by_uid(_plane(root, cfg))["public-alternative.jsp"]
    assert row["access_doors"] == ["bearer+post", "keycard+post+origin"]
    assert row["access_gate"] == "bearer"
    assert row["doors_partial"] is False
    assert not any("public" in d for d in row["access_doors"])


# ===========================================================================
# Normalize before the cap
# ("the cap counts UNIQUE NORMALIZED combos"): the nested-OR/distribution cap
# counts combos AFTER normalization, so duplicate spellings cannot crowd
# out real, distinct bases.
# ===========================================================================

_W8A_CFG = ScanConfig(
    access_gates=[{"label": f"b{i}", "negated_call": f"isB{i}"} for i in range(1, 10)],
    qualifiers=[],
)


def test_w8a_identical_sequential_guards_normalize_before_capping(tmp_path):
    """Two IDENTICAL sequential 4-way OR-of-admits guards
    (`!isB1 && !isB2 && !isB3 && !isB4`, twice) raw-distribute into 16
    combinations -- only 4 genuinely distinct after normalization
    (['b1','b2','b3','b4'], since every 2-part cross-combination is
    absorbed by its own already-present singleton). Must NOT degrade:
    16 raw combos are 4 unique, well under the cap."""
    root = tmp_path / "repo"
    root.mkdir()
    guard = "!isB1(session) && !isB2(session) && !isB3(session) && !isB4(session)"
    (root / "w8a-e1.jsp").write_text(
        '<%\n'
        f'    if ({guard}) {{\n'
        '        response.sendError(403);\n'
        '        return;\n'
        '    }\n'
        f'    if ({guard}) {{\n'
        '        response.sendError(403);\n'
        '        return;\n'
        '    }\n'
        '%>\n', encoding="utf-8")
    row = _by_uid(_plane(root, _W8A_CFG))["w8a-e1.jsp"]
    assert row["access_doors"] == ["b1", "b2", "b3", "b4"]
    assert row["doors_partial"] is False
    assert row["access_refinements"] == []


def test_w8a_genuinely_over_cap_shape_still_degrades(tmp_path):
    """Two DISJOINT sequential guards (3-way OR x 3-way OR, no base
    shared between them) produce 9 combinations -- ALL genuinely
    distinct after normalization (no absorption possible between two
    fully-disjoint 2-part sets) -- still correctly degrades to 8, with
    doors_partial and the cap refinement."""
    root = tmp_path / "repo"
    root.mkdir()
    (root / "w8a-genuine9.jsp").write_text(
        '<%\n'
        '    if (!isB1(session) && !isB2(session) && !isB3(session)) {\n'
        '        response.sendError(403, "none of the first three");\n'
        '        return;\n'
        '    }\n'
        '    if (!isB4(capSession) && !isB5(capSession) && !isB6(capSession)) {\n'
        '        response.sendError(403, "none of the second three");\n'
        '        return;\n'
        '    }\n'
        '%>\n', encoding="utf-8")
    row = _by_uid(_plane(root, _W8A_CFG))["w8a-genuine9.jsp"]
    assert len(row["access_doors"]) == 8
    assert row["doors_partial"] is True
    assert any("base-door OR combinations" in r for r in row["access_refinements"])




# ===========================================================================
# Qualifier-OR guard-path parity ("a sequential
# guard's condition routes through the SAME decomposition as a primary
# branch"): the fold shortcut must never AND-fold every conjunct of a sequential
# guard unconditionally, intercepting BEFORE the standard decomposition's
# own (correct) OR-of-qualifiers result is used.
# ===========================================================================

def test_w8b_sequential_qualifier_or_guard_matches_primary_branch(tmp_path):
    """`if (!isGatekept(session)) {401} if (!refererIsLocal(request) &&
    !guardForm(request, response)) {403}` -- the second guard is a
    De Morgan OR (admits iff origin OR csrf), proven by the SAME
    condition as a PRIMARY branch expanding to
    ['public+origin','public+csrf']. As a sequential guard it must
    expand the SAME way: ['keycard+origin','keycard+csrf'], never
    collapse to the false conjunction ['keycard+origin+csrf']."""
    primary = _row(tmp_path, "w8b-primary.jsp", (
        '<%\n'
        '    if (!refererIsLocal(request) && !guardForm(request, response)) {\n'
        '        response.sendError(403);\n'
        '        return;\n'
        '    }\n'
        '%>\n'))
    assert primary["access_doors"] == ["public+origin", "public+csrf"]

    sequential = _row(tmp_path, "w8b-sequential.jsp", (
        '<%\n'
        '    if (!isGatekept(session)) { response.sendError(401); return; }\n'
        '    if (!refererIsLocal(request) && !guardForm(request, response)) {\n'
        '        response.sendError(403);\n'
        '        return;\n'
        '    }\n'
        '%>\n'))
    assert sequential["access_doors"] == ["keycard+origin", "keycard+csrf"]
    assert sequential["access_gate"] == "keycard"
    assert sequential["doors_partial"] is False


def test_w8b_eight_family_conjunctive_shape_stays_verbatim(tmp_path):
    """Regression guard: the eight-family conjunctive
    shape (`!origin || !csrf`, a single OR-of-negations De Morgan
    combine producing ONE combined door, never two) stays exactly as
    decomposed -- the sixteen-unit table depends on it."""
    row = _row(tmp_path, "w8b-conjunctive.jsp", (
        '<%\n'
        '    if (!bearerKeyMatches(request)\n'
        '            && !(isGatekept(session) && refererIsLocal(request) && guardForm(request, response))) {\n'
        '        response.sendError(403);\n'
        '        return;\n'
        '    }\n'
        '%>\n'))
    assert row["access_doors"] == ["bearer", "keycard+origin+csrf"]
    assert row["doors_partial"] is False


# ===========================================================================
# A MIXED OR -- `!A || (B && C)` -- where A is negated-atomic,
# B (inside the group) is an unclassifiable call, and C (beside B) is
# a real base. _parse_negated_conjunct's own OR-fallback keeps B's own
# unclassifiable refinement once C's real door is found -- pinned with
# a DIRECT, function-level test (bypassing the full pipeline), at the
# _parse_negated_conjunct level itself, independent of anything else
# in the call chain.
#
# `if (!(A || (B && C)))` (a SINGLE outer-wrapping "!" around the WHOLE
# OR) is a different bracketing: the group-check routes it through full
# per-piece decomposition. This section pins `!A || (B && C)` (no outer wrap)
# at the function level -- _parse_negated_conjunct's own contract: never
# silently drop a sibling conjunct's refinement. The masking-shape tests
# further below pin the same shape through the full pipeline.
# ===========================================================================

def test_w8c_mixed_or_never_silently_drops_a_sibling_unclassifiable_refinement(tmp_path):
    """Direct, function-level test of _parse_negated_conjunct (the exact
    location of the OR-fallback): `!someUnknownA(x) ||
    (someUnknownB(y) && isGatekept(session))` -- B is unclassifiable, C
    (isGatekept) is a real base. B's OWN unclassifiable
    refinement must never vanish (doors=[], ONE refinement naming the
    WHOLE raw compound verbatim, partial=True) with the fallback unable to
    even resolve C's real door. Expected: doors=['keycard'], with BOTH A's
    and B's own individual refinements named, exactly the
    per-piece decomposition."""
    access_gates_cfg = [{"label": "keycard", "negated_call": "isGatekept"}]
    term = '!someUnknownA(x) || (someUnknownB(y) && isGatekept(session))'
    doors, refinements, partial, first_bad = sym._parse_negated_conjunct(
        term, term, 0, access_gates_cfg, [], term, {})
    assert doors == ["keycard"]
    assert partial is True
    assert first_bad is True
    assert any("someUnknownA" in r for r in refinements)
    assert any("someUnknownB" in r for r in refinements)


def test_w8c_mixed_or_with_needle_based_real_base(tmp_path):
    """The same direct, function-level test with a contains:-needle
    real base (C = session.getAttribute("panelAccessId")) instead of a
    call-shaped one -- B's own refinement must not vanish here
    either (doors=['session'] with only A's refinement)."""
    access_gates_cfg = [
        {"label": "session", "contains": 'session.getAttribute("panelAccessId")'}]
    term = ('!someUnknownA(x) || (someUnknownB(y) '
           '&& session.getAttribute("panelAccessId") != null)')
    doors, refinements, partial, first_bad = sym._parse_negated_conjunct(
        term, term, 0, access_gates_cfg, [], term, {})
    assert doors == ["session"]
    assert partial is True
    assert any("someUnknownA" in r for r in refinements)
    assert any("someUnknownB" in r for r in refinements)


# ===========================================================================
# The positive-conjunct stage itself
# (_is_entry_gate_if / _condition_has_positive_conjunct /
# _and_chain_has_positive_conjunct) does not disqualify an if as an
# entry-gate CANDIDATE just because a genuinely unclassifiable positive
# call sits inside a parenthesized || alternative of a negated compound.
# The two tests directly above (test_w8c_mixed_or_never_silently_drops_
# a_sibling_unclassifiable_refinement / test_w8c_mixed_or_with_needle_
# based_real_base) prove _parse_negated_conjunct's OWN piece correct at
# the FUNCTION level only, because that stage could block this exact shape from
# ever reaching that function through the real, full pipeline. These
# fixtures close that gap: the SAME shape, this time through _row (the
# real build_file_plane loader), end to end.
# ===========================================================================

def test_w9a_masking_shape_now_unmasked_end_to_end(tmp_path):
    """The masking shape of the mixed-OR section, pinned
    through the FULL pipeline (not just _parse_negated_conjunct
    directly): `!bearerKeyMatches(request) || (positiveUnknown(x) &&
    isGatekept(session))` -- a real base (bearerKeyMatches) sits in the
    negated `!A` branch; a genuinely unclassifiable call (positiveUnknown)
    sits ALONGSIDE a second real base (isGatekept) inside the
    parenthesized `(B && C)` alternative. Reading
    positiveUnknown(x) as a disqualifying positive conjunct nested in
    that OR-branch would throw the WHOLE if out as a non-entry-gate --
    doors=[], gate='public', partial=False (fail-open: two real bases
    silently vanish with no partial flag to show anything was lost).
    Expected: the if stays an entry-gate candidate, BOTH real bases
    classify, and the unclassifiable piece is correctly named via a
    doors_partial refinement instead of silently disappearing."""
    row = _row(tmp_path, "w9a-masking.jsp", (
        '<%\n'
        '    if (!bearerKeyMatches(request) || (positiveUnknown(x) && isGatekept(session))) {\n'
        '        response.sendError(403);\n'
        '        return;\n'
        '    }\n'
        '%>\n'))
    assert row["access_doors"] == ["bearer", "keycard"]
    assert row["access_gate"] == "bearer"
    assert row["doors_partial"] is True
    assert any("positiveUnknown(x)" in r and "could not classify as a door" in r
              for r in row["access_refinements"])


def test_w9a_f2_own_scoping_example_still_disqualifies(tmp_path):
    """Regression sentinel for the positive-conjunct stage's OWN established
    case (also covered independently in
    test_symbols_negref.py::test_f2_branch_scoped_positive_conjunct_is_
    not_an_entry_gate) -- a FLAT, TOP-LEVEL && chain (no enclosing ||
    at all) where a leading positive STRING-LITERAL-EQUALITY conjunct
    ("keycard".equals(h.key)) scopes the whole check to one harness
    branch of a multi-purpose endpoint. This never reaches the narrowed OR-branch
    recursion at all -- it goes through the single-branch
    tail (in_or_branch=False), unaffected by that narrowing -- so it
    must still disqualify."""
    row = _row(tmp_path, "w9a-scoping-unaffected.jsp", (
        '<%\n'
        '    if ("keycard".equals(h.key) && !__unlocked && !isGatekept(session)) {\n'
        '        response.sendError(403, "keycard harness is gatekept");\n'
        '        return;\n'
        '    }\n'
        '%>\n'))
    assert row["access_doors"] == []
    assert row["access_gate"] == "public"
    assert row["doors_partial"] is False


def test_w9a_mixed_shape_flat_positive_conjunct_still_disqualifies(tmp_path):
    """The required 'mixed shape' pin: a positive conjunct
    AND-ed directly with a negated base, `positiveUnknown(x) &&
    !isGatekept(session)` -- NO top-level || anywhere in the condition
    at all. This PINS it as still disqualifying: this shape is
    structurally identical to the positive-conjunct stage's own scoping example one test
    above (a flat, top-level && chain, never nested inside a
    parenthesized OR-branch) -- it is NOT "an unclassifiable piece
    inside a NEGATED COMPOUND's OR-branch" (the narrow OR-branch carve-out),
    it is a bare, top-level positive-conjunct-scopes-a-negated-chain
    shape, exactly the positive-conjunct stage's own territory. It goes
    through the SAME single-branch tail as the test above
    (in_or_branch=False), so it is completely unaffected by the OR-branch
    carve-out and must keep disqualifying -- doors=[], gate='public',
    partial=False."""
    row = _row(tmp_path, "w9a-mixed.jsp", (
        '<%\n'
        '    if (positiveUnknown(x) && !isGatekept(session)) {\n'
        '        response.setStatus(403);\n'
        '        mixedTrail.add("flat positive conjunct");\n'
        '        return;\n'
        '    }\n'
        '%>\n'))
    assert row["access_doors"] == []
    assert row["access_gate"] == "public"
    assert row["doors_partial"] is False


# ===========================================================================
# Branch-local disqualification
# ("disqualification is BRANCH-LOCAL"): a scoping-shape conjunct nested
# inside ONE || branch's && chain does not disqualify the WHOLE if --
# only that ONE chain is invisible; a real base in a SIBLING
# branch still classifies. The OR-branch aggregation in
# _condition_has_positive_conjunct is per-branch: any() over the
# branches would let ONE scoping branch veto the entire if.
# ===========================================================================

def test_w10a_scoping_branch_invisible_sibling_bearer_still_classifies(tmp_path):
    """The shape: `!bearerKeyMatches(request) ||
    (h.hasNext() && "keycard".equals(h.key))`. The second || branch's
    && chain carries a bare, POSITIVE string-literal-equality
    ("keycard".equals(h.key), the scoping shape) alongside
    an unrelated unclassified call (h.hasNext()) -- this makes the
    WHOLE chain invisible (same posture as the flat scoping
    case, scoped to just this one branch), not "unclassifiable"
    -- no refinement, no partial. Disqualifying the whole if gives doors=[], gate=
    'public', partial=False (fail-open -- the sibling bearer door
    silently vanishes). Expected: doors=['bearer'], gate='bearer',
    partial=False."""
    row = _row(tmp_path, "w10a-repro.jsp", (
        '<%\n'
        '    if (!bearerKeyMatches(request) || (h.hasNext() && "keycard".equals(h.key))) {\n'
        '        response.sendError(403);\n'
        '        return;\n'
        '    }\n'
        '%>\n'))
    assert row["access_doors"] == ["bearer"]
    assert row["access_gate"] == "bearer"
    assert row["doors_partial"] is False
    assert row["access_refinements"] == []


def test_w10a_scoping_branch_first_in_source_order_same_result(tmp_path):
    """Order swapped -- the scoping branch now comes FIRST in source
    order: `("keycard".equals(h.key) && h.hasNext()) ||
    !bearerKeyMatches(request)`. PIN: doors/gate are IDENTICAL to the
    non-swapped shape (['bearer'], 'bearer') -- a scoping-only chain is
    INVISIBLE, not UNCLASSIFIABLE, so it never trips the first-
    alternative positional rule even when it sits first: gate is the
    real 'bearer' base, never demoted to 'unverified' just because the
    invisible chain happened to come first in the text."""
    row = _row(tmp_path, "w10a-swapped.jsp", (
        '<%\n'
        '    if (("keycard".equals(h.key) && h.hasNext()) || !bearerKeyMatches(request)) {\n'
        '        response.sendError(403, "harness token missing");\n'
        '        return;\n'
        '    }\n'
        '%>\n'))
    assert row["access_doors"] == ["bearer"]
    assert row["access_gate"] == "bearer"
    assert row["doors_partial"] is False
    assert row["access_refinements"] == []


def test_w10a_both_branches_scoping_whole_if_still_invisible(tmp_path):
    """Both || branches are themselves bare scoping literals --
    `"keycard".equals(h.key) || "guest".equals(h.key)` -- no real base,
    no unclassified call, ANYWHERE in the condition. The
    whole if stays invisible (every non-guard
    branch is scoping-only), doors=[], gate='public', partial=False --
    proving per-branch disqualification holds WITHOUT
    weakening the all-scoping case, which still correctly disqualifies
    the whole condition."""
    row = _row(tmp_path, "w10a-both-scoping.jsp", (
        '<%\n'
        '    if ("keycard".equals(h.key) || "guest".equals(h.key)) {\n'
        '        response.sendError(403);\n'
        '        return;\n'
        '    }\n'
        '%>\n'))
    assert row["access_doors"] == []
    assert row["access_gate"] == "public"
    assert row["doors_partial"] is False


def test_w10a_f2_flat_scoping_example_unchanged(tmp_path):
    """Regression sentinel: the flat scoping shape (a
    FLAT, top-level && chain, no || at all) -- `"keycard".equals(h.key)
    && !__unlocked && !isGatekept(session)`. This never reaches the
    OR-branch aggregation at all (no top-level || in the
    condition) -- it goes through the single-branch tail, completely
    unaffected. Expected: doors=[], gate='public', partial=False."""
    row = _row(tmp_path, "w10a-flat-scoping.jsp", (
        '<%\n'
        '    if ("keycard".equals(h.key) && !__unlocked && !isGatekept(session)) {\n'
        '        response.sendError(403);\n'
        '        flatTrail.add("harness scoped");\n'
        '        return;\n'
        '    }\n'
        '%>\n'))
    assert row["access_doors"] == []
    assert row["access_gate"] == "public"
    assert row["doors_partial"] is False


def test_w10a_w9a_masking_shape_unchanged(tmp_path):
    """The masking-shape fixture, unaffected by the branch-local check:
    `!bearerKeyMatches(request) || (positiveUnknown(x) && isGatekept(session))`
    -- positiveUnknown(x) is a genuinely unclassifiable call, NOT a
    scoping-shape string-literal-equality, so the scoping-only-
    chain check never fires here; the mixed-OR fallback still
    names it as a partial refinement."""
    row = _row(tmp_path, "masking-unchanged.jsp", (
        '<%\n'
        '    if (!bearerKeyMatches(request) || (positiveUnknown(x) && isGatekept(session))) {\n'
        '        response.sendError(403);\n'
        '        return;\n'
        '    }\n'
        '%>\n'))
    assert row["access_doors"] == ["bearer", "keycard"]
    assert row["access_gate"] == "bearer"
    assert row["doors_partial"] is True
    assert any("positiveUnknown(x)" in r and "could not classify as a door" in r
              for r in row["access_refinements"])


def test_w10a_w9a_mixed_shape_unchanged(tmp_path):
    """The 'mixed shape' pin, unaffected by the branch-local check: a
    flat, top-level `positiveUnknown(x) && !isGatekept(session)`
    (no || at all) -- goes through the single-branch tail, never
    touched by the OR-branch aggregation. Still
    disqualifies: doors=[], gate='public', partial=False."""
    row = _row(tmp_path, "mixed-unchanged.jsp", (
        '<%\n'
        '    if (positiveUnknown(x) && !isGatekept(session)) {\n'
        '        response.sendError(403, "scoped to the unknown branch");\n'
        '        return;\n'
        '    }\n'
        '%>\n'))
    assert row["access_doors"] == []
    assert row["access_gate"] == "public"
    assert row["doors_partial"] is False


def test_w10a_qualifier_shaped_string_literal_never_mistaken_for_scoping(tmp_path):
    """Regression guard for a collision with the branch-local check:
    the post-qualified idiom: `boolean feedOpen` is
    bearerKeyMatches(feedCall) OR the AND of isGatekept(feedSession), the
    method comparison, refererIsLocal(feedCall) and guardForm(session,
    feedCall); then `if (!feedOpen) {...}`. The method comparison
    `"POST".equals(request.getMethod())` is SYNTACTICALLY
    a string-literal-equality call, exactly the scoping shape, but
    it IS a configured qualifier (+post) -- a real, classified shape,
    never scoping. The _and_chain_has_unclassified_scoping_literal
    check must recognize this via its own _classify_leaf_term dry-run
    and never discard this chain. Expected:
    ['bearer', 'keycard+post+origin+csrf']."""
    row = _row(tmp_path, "post-assigned-unchanged.jsp", (
        '<%\n'
        '    boolean feedOpen = bearerKeyMatches(feedCall)\n'
        '        || (isGatekept(feedSession) && /* posted pulls */ "POST".equals(request.getMethod(/* sent by the pull form */))\n'
        '            && refererIsLocal(feedCall) && guardForm(session, feedCall));\n'
        '    if (!feedOpen) {\n'
        '        response.sendError(403, "feed pull refused");\n'
        '        return;\n'
        '    }\n'
        '%>\n'))
    assert row["access_doors"] == ["bearer", "keycard+post+origin+csrf"]
    assert row["access_gate"] == "bearer"
    assert row["doors_partial"] is False



# ===========================================================================
# A BARE, unparenthesized scoping literal reaches
# _parse_negated_conjunct's own single-term tail directly (no && of
# its own, so it never touches _decompose_and_level's branch-local check at
# all); the tests below pin this path consistent with the
# pinned parenthesized-form behavior.
# ===========================================================================

def test_w11a_bare_scoping_literal_first_in_source_order(tmp_path):
    """The exact bare (unparenthesized) shape, scoping piece first:
    `"keycard".equals(h.key) || !bearerKeyMatches(request)`. Without
    scoping recognition in the single-term tail the result would be
    gate='unverified', partial=True, a noise refinement naming the
    scoping literal. Expected: doors=['bearer'], gate='bearer',
    partial=False, refinements=[] -- exactly what the parenthesized
    form's own pinned test (test_w10a_scoping_branch_first_in_source_
    order_same_result) already asserts for the same shape."""
    row = _row(tmp_path, "w11a-bare-scoping-first.jsp", (
        '<%\n'
        '    if ("keycard".equals(h.key) || !bearerKeyMatches(request)) {\n'
        '        response.setStatus(403);\n'
        '        bareTrail.add("bare scoping first");\n'
        '        return;\n'
        '    }\n'
        '%>\n'))
    assert row["access_doors"] == ["bearer"]
    assert row["access_gate"] == "bearer"
    assert row["doors_partial"] is False
    assert row["access_refinements"] == []


def test_w11a_bare_scoping_literal_second_in_source_order(tmp_path):
    """Order swapped: `!bearerKeyMatches(request) || "keycard".equals(h.key)`.
    Identical result to the scoping-first fixture -- doors=['bearer'],
    gate='bearer', partial=False, refinements=[]."""
    row = _row(tmp_path, "w11a-bare-scoping-second.jsp", (
        '<%\n'
        '    if (!bearerKeyMatches(request) || "keycard".equals(h.key)) {\n'
        '        response.sendError(403);\n'
        '        return;\n'
        '    }\n'
        '%>\n'))
    assert row["access_doors"] == ["bearer"]
    assert row["access_gate"] == "bearer"
    assert row["doors_partial"] is False
    assert row["access_refinements"] == []


def test_w11a_cosmetic_three_way_or_scoping_contributes_no_noise(tmp_path):
    """The cosmetic instance: `!bearerKeyMatches(request) ||
    "keycard".equals(h.key) || positiveUnknown(x)` -- THREE OR
    branches: a real base, a bare scoping literal, and a genuinely
    unclassifiable call. Expected: doors=['bearer'], gate='bearer',
    partial=True, with exactly ONE refinement -- naming ONLY
    positiveUnknown(x). The scoping piece must contribute NO noise
    refinement of its own (it stays invisible), while the genuinely
    unclassifiable piece still correctly gets its own partial +
    refinement (the mixed-OR fallback)."""
    row = _row(tmp_path, "w11a-cosmetic.jsp", (
        '<%\n'
        '    if (!bearerKeyMatches(request) || "keycard".equals(h.key) || positiveUnknown(x)) {\n'
        '        response.sendError(403);\n'
        '        return;\n'
        '    }\n'
        '%>\n'))
    assert row["access_doors"] == ["bearer"]
    assert row["access_gate"] == "bearer"
    assert row["doors_partial"] is True
    assert len(row["access_refinements"]) == 1
    assert "positiveUnknown(x)" in row["access_refinements"][0]
    assert "keycard" not in row["access_refinements"][0]


def test_w11a_negated_scoping_literal_is_a_real_refusing_condition(tmp_path):
    """Regression guard for the polarity distinction the bare-literal check
    depends on: `!"keycard".equals(h.key) || !bearerKeyMatches(request)` --
    the FIRST piece is a NEGATED string-literal-equality, never treated
    as scoping-invisible (only the bare POSITIVE form is).
    It stays genuinely unclassifiable (no configured rule matches
    "key is not keycard"), correctly escalating gate to 'unverified'
    via the first-alternative positional rule since it is the FIRST alternative."""
    row = _row(tmp_path, "w11a-negated-scoping.jsp", (
        '<%\n'
        '    if (!"keycard".equals(h.key) || !bearerKeyMatches(request)) {\n'
        '        response.sendError(403, "keycard harness with a token");\n'
        '        return;\n'
        '    }\n'
        '%>\n'))
    assert row["access_doors"] == ["bearer"]
    assert row["access_gate"] == "unverified"
    assert row["doors_partial"] is True


def test_w11a_w10a_pins_unchanged(tmp_path):
    """All four of the branch-local check's pinned shapes keep their results with the
    _is_unclassified_scoping_literal helper (the sibling-bearer shape,
    order-swapped, both-branches-scoping, and the flat scoping
    example): the helper does not alter any of the branch-local check's
    pinned behavior."""
    row = _row(tmp_path, "w11a-w10a-repro.jsp", (
        '<%\n'
        '    if (!bearerKeyMatches(request) || (h.hasNext() && "keycard".equals(h.key))) {\n'
        '        response.sendError(403, "repro: token first");\n'
        '        return;\n'
        '    }\n'
        '%>\n'))
    assert row["access_doors"] == ["bearer"]
    assert row["access_gate"] == "bearer"
    assert row["doors_partial"] is False

    row = _row(tmp_path, "w11a-w10a-swapped.jsp", (
        '<%\n'
        '    if (("keycard".equals(h.key) && h.hasNext()) || !bearerKeyMatches(request)) {\n'
        '        response.sendError(403);\n'
        '        swapTrail.add("swapped repro");\n'
        '        return;\n'
        '    }\n'
        '%>\n'))
    assert row["access_doors"] == ["bearer"]
    assert row["access_gate"] == "bearer"
    assert row["doors_partial"] is False

    row = _row(tmp_path, "w11a-w10a-both-scoping.jsp", (
        '<%\n'
        '    if ("keycard".equals(h.key) || "guest".equals(h.key)) {\n'
        '        response.sendError(403, "harness branches only");\n'
        '        return;\n'
        '    }\n'
        '%>\n'))
    assert row["access_doors"] == []
    assert row["access_gate"] == "public"
    assert row["doors_partial"] is False

    row = _row(tmp_path, "w11a-w10a-flat-scoping.jsp", (
        '<%\n'
        '    if ("keycard".equals(h.key) && !__unlocked && !isGatekept(session)) {\n'
        '        response.sendError(403, "flat chain still scoped");\n'
        '        return;\n'
        '    }\n'
        '%>\n'))
    assert row["access_doors"] == []
    assert row["access_gate"] == "public"
    assert row["doors_partial"] is False