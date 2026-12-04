"""Negated-refusal gate patterns:
the "gate vocabulary", where the true discriminator is a pattern, not a
substring. Every fixture below is built from the SHAPE of JSP gate
code, authored fresh -- never copied from any tree -- the same discipline
test_review_fixpass.py's codelib fixtures already state.

Every acceptance-level test routes through the REAL loader
(build_inventory + symbols.build_file_plane), never a hand-built row dict
-- the same convention
test_symbols_routedness.py established for the sibling routedness tests.
A handful of pure-function tests of negated_refusal_present/
classify_access_gate sit alongside them for fast, precise edge-case
coverage (the `!=` guard, backward compatibility when `routedness` is
omitted) where the real loader adds nothing a hand-built string wouldn't.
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


_KEYCARD_RULE = [{"label": "keycard", "negated_call": "isGatekept"}]


# ===========================================================================
# The include-directive `contains` rules stay, unaffected.
# ===========================================================================

def test_clause2_include_directive_contains_rule_still_works(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "page.jsp").write_text(
        '<%@ include file="/WEB-INF/kit/door-check.jsp" %>\n<%! %>\n',
        encoding="utf-8")
    cfg = ScanConfig()
    cfg.access_gates = [
        {"label": "keycard", "contains": "kit/door-check.jsp"}]
    row = _by_uid(_plane(root, cfg))["page.jsp"]
    assert row["access_gate"] == "keycard"


# ===========================================================================
# Argument-agnostic negated-refusal calls, all three
# shapes, and the two negative cases (positive conditional, no-refusal).
# ===========================================================================

def test_clause34_direct_negated_call_with_refusal_is_a_gate(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "guarded.jsp").write_text(
        '<%\n'
        '    if (!isGatekept(sess)) {\n'          # argument-agnostic: "sess", not "session"
        '        response.sendError(404);\n'
        '        return;\n'
        '    }\n'
        '%>\n', encoding="utf-8")
    row = _by_uid(_plane(root, ScanConfig(access_gates=_KEYCARD_RULE)))["guarded.jsp"]
    assert row["access_gate"] == "keycard"


def test_clause4_positive_conditional_is_never_a_gate(tmp_path):
    """The positive-widget shape: a POSITIVE isGatekept check
    that renders an extra widget on an otherwise-public page. Must never
    be labelled keycard -- the defect a naive substring rule would cause."""
    root = tmp_path / "repo"
    root.mkdir()
    (root / "positive-widget.jsp").write_text(
        '<%\n'
        '    if (isGatekept(session)) {\n'
        '        // render extra widget -- never a refusal\n'
        '    }\n'
        '%>\n', encoding="utf-8")
    row = _by_uid(_plane(root, ScanConfig(access_gates=_KEYCARD_RULE)))["positive-widget.jsp"]
    assert row["access_gate"] == "public"


def test_clause4_bare_return_of_call_no_negation_is_never_a_gate(tmp_path):
    """A bare-return shape:
    `try { return isGatekept(sess); }
    catch (IllegalStateException alreadyInvalidated) { return false; }`
    -- no bang, no if. A positive-style holdback carries no
    label."""
    root = tmp_path / "repo"
    root.mkdir()
    (root / "bare-return.jsp").write_text(
        '<%!\n'
        '    private static boolean canBeVerified(HttpSession sess) {\n'
        '        try { return isGatekept(sess); }\n'
        '        catch (IllegalStateException alreadyInvalidated) { return false; }\n'
        '    }\n'
        '%>\n', encoding="utf-8")
    row = _by_uid(_plane(root, ScanConfig(access_gates=_KEYCARD_RULE)))["bare-return.jsp"]
    assert row["access_gate"] == "public"


def test_clause4_negated_call_without_a_refusal_branch_is_not_a_gate(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "page.jsp").write_text(
        '<%\n'
        '    if (!isGatekept(session)) {\n'
        '        logSomething();\n'          # no sendError/setStatus/sendRedirect/return
        '    }\n'
        '%>\n', encoding="utf-8")
    row = _by_uid(_plane(root, ScanConfig(access_gates=_KEYCARD_RULE)))["page.jsp"]
    assert row["access_gate"] == "public"


def test_clause4_compound_condition_both_terms_reach_the_shared_refusal(tmp_path):
    """A compound-condition shape:
    `if (!isBearerOk(request) && !isGatekept(session)) { ...refuse... }`
    -- _KEYCARD_RULE registers ONLY isGatekept, so isBearerOk (the
    FIRST source-order alternative) is genuinely unclassifiable here --
    the legacy
    access_gate becomes "unverified", never silently standing in
    "keycard" (the SECOND door) for a first branch that was never
    actually classified. The de-morgan/compound-condition detection
    mechanism itself still works -- "keycard" DOES land in doors, and
    doors_partial says why the label can't just be it."""
    root = tmp_path / "repo"
    root.mkdir()
    (root / "door-check.jsp").write_text(
        '<%\n'
        '    if (!isBearerOk(request) && !isGatekept(session)) {\n'
        '        response.setStatus(404);\n'
        '        return;\n'
        '    }\n'
        '%>\n', encoding="utf-8")
    row = _by_uid(_plane(root, ScanConfig(access_gates=_KEYCARD_RULE)))["door-check.jsp"]
    assert row["access_gate"] == "unverified"
    assert "keycard" in row["access_doors"]
    assert row["doors_partial"] is True


def test_clause4_negated_group_de_morgan_shape(tmp_path):
    """A De Morgan shape: the call sits UN-negated
    inside a parenthesized group that is itself negated --
    `if (!v12GateOk && !(isGatekept(session) && refererIsLocal(request))) {...}`"""
    root = tmp_path / "repo"
    root.mkdir()
    (root / "de-morgan.jsp").write_text(
        '<%\n'
        '    boolean v12GateOk = false;\n'
        '    if (!v12GateOk && !(isGatekept(session) && refererIsLocal(request))) {\n'
        '        response.sendError(403, "key or keycard sign-in");\n'
        '        return;\n'
        '    }\n'
        '%>\n', encoding="utf-8")
    row = _by_uid(_plane(root, ScanConfig(access_gates=_KEYCARD_RULE)))["de-morgan.jsp"]
    # v12GateOk
    # is a bare boolean this minimal config has no rule for (no
    # bearer_idiom configured either) -- the FIRST source-order
    # alternative is genuinely unclassifiable, so access_gate is the
    # reserved "unverified", never the second door standing in for it.
    # The de-morgan group detection itself still works:
    # "keycard+origin" DOES land in doors.
    assert row["access_gate"] == "unverified"
    assert "keycard" in row["access_doors"][0]
    assert row["doors_partial"] is True


def test_clause4_boolean_assignment_then_negated_variable(tmp_path):
    """A boolean-assignment shape: isGatekept is not the
    first term of the assignment's right-hand side.

    An unclassifiable first alternative forces `unverified`
    POSITIONALLY across a top-level '||' too -- `isCardOk` (the
    textually-first OR-branch in THIS config, which only names
    `isGatekept`) is unclassifiable, so the legacy label must not
    silently claim "keycard" (a LATER, classified alternative)
    standing in for a branch that was never really first. There is no
    "exempt across ||" carve-out; `unverified` is
    the correct, honest answer here -- `keycard` still appears in
    the full `doors` list, only the single-label legacy field turns
    fail-closed."""
    root = tmp_path / "repo"
    root.mkdir()
    (root / "assigned-flag.jsp").write_text(
        '<%\n'
        '    boolean reportAccess = isCardOk(request)\n'
        '                  || (isGatekept(session) && refererIsLocal(request));\n'
        '    if (!reportAccess) {\n'
        '        response.setStatus(403);\n'
        '        reportAudit.refused(request);\n'
        '        return;\n'
        '    }\n'
        '%>\n', encoding="utf-8")
    row = _by_uid(_plane(root, ScanConfig(access_gates=_KEYCARD_RULE)))["assigned-flag.jsp"]
    assert row["access_gate"] == "unverified"
    assert row["access_doors"] == ["keycard"]
    assert row["doors_partial"] is True


def test_clause4_boolean_assignment_only_the_refusing_check_counts(tmp_path):
    """The inverted-pair trap: the FIRST `if (!mayCopy)` does
    NOT itself refuse -- a bearer fallback inside it can flip `mayCopy` back
    to true; only the SECOND `if (!mayCopy)` reaches a refusal. The engine
    must try every later negated check, not stop at the nearest one."""
    root = tmp_path / "repo"
    root.mkdir()
    (root / "inverted-pair.jsp").write_text(
        '<%\n'
        '    boolean mayCopy = isGatekept(session) && refererIsLocal(request);\n'
        '    if (!mayCopy) {\n'
        '        if (bearerMatches(request.getHeader("X-Backfill-Key"))) mayCopy = true;\n'
        '    }\n'
        '    if (!mayCopy) {\n'
        '        response.sendError(401, "backfill copy refused");\n'
        '        return;\n'
        '    }\n'
        '%>\n', encoding="utf-8")
    row = _by_uid(_plane(root, ScanConfig(access_gates=_KEYCARD_RULE)))["inverted-pair.jsp"]
    assert row["access_gate"] == "keycard"


# ===========================================================================
# inPod is a qualifier on a door, never a door itself: a rule
# named for a DIFFERENT function must never match a inPod( call, even
# though inPod( is itself negated-refusal shaped.
# ===========================================================================

def test_clause5_inpod_never_satisfies_a_differently_named_rule(tmp_path):
    """a rule named for a
    DIFFERENT function still never satisfies inPod( -- but `inPod` here
    is a real, well-formed, negated call refusing with a genuine 403,
    simply not in THIS config's own vocabulary. There is no
    "unconfigured call is a benign vocabulary gap" carve-out
    -- the posture reads this as the unclassifiable case: the
    reader genuinely does not know what `inPod` means here, and must
    say so (`unverified` + a refinement naming the call verbatim) rather
    than silently exporting `public`."""
    root = tmp_path / "repo"
    root.mkdir()
    (root / "runtime-scope.jsp").write_text(
        '<%\n'
        '    if (!inPod(session, request, "finance")) {\n'
        '        response.sendError(403);\n'
        '        return;\n'
        '    }\n'
        '%>\n', encoding="utf-8")
    row = _by_uid(_plane(root, ScanConfig(access_gates=_KEYCARD_RULE)))["runtime-scope.jsp"]
    assert row["access_gate"] == "unverified"
    assert row["doors_partial"] is True
    assert any("inPod" in r for r in row["access_refinements"])


# ===========================================================================
# The inline bearer idiom (constant-time MessageDigest.isEqual)
# is a bearer door even without isBearerOk(, via the SAME negated-refusal
# mechanism (a dotted call name).
# ===========================================================================

def test_clause6_messagedigest_isequal_negated_refusal_is_bearer(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "unit-x.jsp").write_text(
        '<%\n'
        '    byte[] presented = auth.substring(7).getBytes();\n'
        '    if (!MessageDigest.isEqual(secretBytes, presented)) {\n'
        '        response.sendError(403);\n'
        '        return;\n'
        '    }\n'
        '%>\n', encoding="utf-8")
    cfg = ScanConfig(access_gates=[
        {"label": "bearer", "negated_call": "MessageDigest.isEqual"}])
    row = _by_uid(_plane(root, cfg))["unit-x.jsp"]
    assert row["access_gate"] == "bearer"


# ===========================================================================
# Routedness first: gate labels only for units that are routed
# AND not container-denied. Consumed from symbols.classify_routedness,
# never recomputed.
# ===========================================================================

def test_clause1_web_inf_unit_never_gets_a_gate_even_with_matching_content(tmp_path):
    """An internal fragment's shape: it DEFINES
    isGatekept() and is never itself HTTP-reachable (WEB-INF is never
    served, by spec, independent of web.xml)."""
    root = tmp_path / "repo"
    (root / "WEB-INF" / "kit").mkdir(parents=True)
    (root / "WEB-INF" / "kit" / "internal-fragment.jsp").write_text(
        '<%!\n'
        '    public static boolean isGatekept(HttpSession session) {\n'
        '        if (!isGatekept(session)) {'
        ' response.sendError(404, "no desk here"); return false; }\n'
        '        return true;\n'
        '    }\n'
        '%>\n', encoding="utf-8")
    cfg = ScanConfig(webroot=".", access_gates=_KEYCARD_RULE)
    row = _by_uid(_plane(root, cfg))["WEB-INF/kit/internal-fragment.jsp"]
    assert row["routedness"] == "internal"
    # "internal" JOINS the exported
    # label set rather than falling through to the
    # configured default -- the routedness field keeps riding alongside.
    assert row["access_gate"] == "internal"


def test_clause1_container_denied_unit_never_gets_a_gate(tmp_path):
    """The sealed-folder shape: a
    web.xml deny-all on the unit's own path makes it container-denied,
    which routedness resolves to "internal" -- gate matching must not run."""
    root = tmp_path / "repo"
    root.mkdir()
    (root / "WEB-INF").mkdir()
    (root / "WEB-INF" / "web.xml").write_text(
        "<web-app>\n"
        "  <security-constraint>\n"
        "    <display-name>sealed folder</display-name>\n"
        "    <web-resource-collection>\n"
        "      <web-resource-name>sealed pages</web-resource-name>\n"
        "      <url-pattern>/sealed/*</url-pattern>  <!-- every sealed page -->\n"
        "    </web-resource-collection>\n"
        "    <!-- no role-name: the container refuses every caller -->\n"
        "    <auth-constraint/>\n"
        "  </security-constraint>\n"
        "</web-app>\n", encoding="utf-8")
    (root / "sealed").mkdir()
    (root / "sealed" / "unit-x.jsp").write_text(
        '<%\n'
        '    if (!isGatekept(session)) {'
        ' response.sendError(404, "sealed pages are not served"); return; }\n'
        '%>\n', encoding="utf-8")
    cfg = ScanConfig(webroot=".", access_gates=_KEYCARD_RULE)
    row = _by_uid(_plane(root, cfg))["sealed/unit-x.jsp"]
    assert row["routedness"] == "internal"
    # same "internal" label, not the configured default.
    assert row["access_gate"] == "internal"


def test_clause1_web_routed_sibling_still_gets_the_gate(tmp_path):
    """The same content, OUTSIDE WEB-INF and with no web.xml at all:
    routedness is UNKNOWN (not proven internal), so matching still
    proceeds -- guards against routedness-first going too far and silently going
    dark for every scan/customer with no web.xml."""
    root = tmp_path / "repo"
    root.mkdir()
    (root / "guarded.jsp").write_text(
        '<%\n'
        '    if (!isGatekept(session)) {\n'
        '        response.setStatus(404);\n'
        '        siblingTrail.add("guarded page refused");\n'
        '        return;\n'
        '    }\n'
        '%>\n', encoding="utf-8")
    row = _by_uid(_plane(root, ScanConfig(access_gates=_KEYCARD_RULE)))["guarded.jsp"]
    assert row["routedness"] != "internal"
    assert row["access_gate"] == "keycard"


# ===========================================================================
# THE COMMENT-BLANKING LAW -- a gate marker inside a // line comment must
# never be read as code, the same as one inside <%-- --%>. All THREE
# JSP comment syntaxes are exercised; a marker inside a string literal
# must survive (blank_comments_only blanks comments only, never strings).
# ===========================================================================

def test_comment_blanking_hides_a_gate_call_in_a_jsp_comment(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "page.jsp").write_text(
        '<%--\n'
        '    if (!isGatekept(session)) { response.sendError(403, "retired door"); return; }\n'
        '--%>\n<%! %>\n', encoding="utf-8")
    row = _by_uid(_plane(root, ScanConfig(access_gates=_KEYCARD_RULE)))["page.jsp"]
    assert row["access_gate"] == "public"


def test_comment_blanking_hides_a_gate_call_in_a_java_line_comment(tmp_path):
    """The defect class: a matcher that blanked
    only <%-- --%> would let a marker inside a // line survive into the matched
    text. This engine's blank_comments_only handles all three syntaxes."""
    root = tmp_path / "repo"
    root.mkdir()
    (root / "page.jsp").write_text(
        '<%\n'
        '    // if (!isGatekept(session)) {'
        ' response.sendError(401, "kept for the old menu"); return; }\n'
        '    boolean x = true;\n'
        '%>\n', encoding="utf-8")
    row = _by_uid(_plane(root, ScanConfig(access_gates=_KEYCARD_RULE)))["page.jsp"]
    assert row["access_gate"] == "public"


def test_comment_blanking_hides_a_gate_call_in_a_java_block_comment(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "page.jsp").write_text(
        '<%\n'
        '    /* if (!isGatekept(session)) {'
        ' response.setStatus(404); pageWithdrawn = true; return; } */\n'
        '    boolean x = true;\n'
        '%>\n', encoding="utf-8")
    row = _by_uid(_plane(root, ScanConfig(access_gates=_KEYCARD_RULE)))["page.jsp"]
    assert row["access_gate"] == "public"


def test_comment_blanking_marker_inside_a_string_literal_survives(tmp_path):
    """The refusal target (a login redirect path) lives inside a STRING
    literal -- only comment spans are blanked, never string content. If
    string content were wrongly blanked too, "login" would vanish and this
    would false-negative."""
    root = tmp_path / "repo"
    root.mkdir()
    (root / "page.jsp").write_text(
        '<%\n'
        '    if (!isGatekept(session)) {\n'
        '        response.sendRedirect("/front/login.jsp?next=x");\n'
        '        return;\n'
        '    }\n'
        '%>\n', encoding="utf-8")
    row = _by_uid(_plane(root, ScanConfig(access_gates=_KEYCARD_RULE)))["page.jsp"]
    assert row["access_gate"] == "keycard"


# ===========================================================================
# Pure-function edge cases -- fast, precise, no real-loader overhead needed.
# ===========================================================================

def test_negated_refusal_present_guards_against_not_equal_operator():
    text = 'if (x != isGatekept(session)) { response.sendError(403, "flag mismatch"); return; }'
    assert sym.negated_refusal_present(text, "isGatekept") is False


def test_classify_access_gate_backward_compatible_when_routedness_omitted():
    """A caller that never passes `routedness` gets plain unconditional
    matching: the parameter is optional and its absence changes nothing."""
    text = ('if (!isGatekept(session)) {'
            ' response.setStatus(401); deskTrail.add("refused"); return; }')
    assert sym.classify_access_gate(text, _KEYCARD_RULE, "public") == "keycard"


def test_classify_access_gate_internal_routedness_short_circuits():
    text = 'if (!isGatekept(session)) { response.sendError(404, "internal desk include"); return; }'
    # routedness=="internal" resolves to the "internal" label
    # itself, not the configured default.
    assert sym.classify_access_gate(
        text, _KEYCARD_RULE, "public", routedness="internal") == "internal"


def test_classify_access_gate_unknown_routedness_still_matches():
    """UNKNOWN_ROUTEDNESS (web.xml absent/unparseable) is NOT the same
    claim as "internal" -- matching still proceeds (see
    test_clause1_web_routed_sibling_still_gets_the_gate for the real-loader
    version of this same guarantee)."""
    text = ('if (!isGatekept(session)) {\n'
            '    response.sendError(403, "this page is for desk staff");\n'
            '    return;\n'
            '}')
    assert sym.classify_access_gate(
        text, _KEYCARD_RULE, "public",
        routedness=sym.UNKNOWN_ROUTEDNESS) == "keycard"


# ===========================================================================
# End-to-end: the negated_call gate flows through codelib's byte-stable
# export exactly like any `contains` gate already does -- no fork.
# ===========================================================================

def test_negated_call_gate_flows_through_codelib_export(tmp_path):
    from ambitgraph.pipeline import advance
    from ambitgraph import codelib

    root = tmp_path / "repo"
    root.mkdir()
    (root / "guarded.jsp").write_text(
        '<%\n'
        '    if (!isGatekept(session)) {\n'
        '        response.sendError(404, "nothing to see at this address");\n'
        '        return;\n'
        '    }\n'
        '%>\n', encoding="utf-8")
    cfg = ScanConfig(access_gates=_KEYCARD_RULE)
    out = tmp_path / "repo_scan"
    advance(root, cfg, out)
    payload = codelib.build_codelib_export(out)
    unit = next(u for u in payload["units"] if u["id"] == "guarded.jsp")
    assert unit["gate"] == "keycard"


# ===========================================================================
# Each test below pins one negated-refusal reproduction. The
# product law that rules every one of these: a FALSE
# GATE LABEL (protected-when-not) is the worst direction -- fail
# toward public/unlabelled whenever a claim is unprovable.
# ===========================================================================

# ---------------------------------------------------------------------------
# A bare `return;` only counts as a refusal when NO content was
# emitted first in that branch (a branch that already printed content, then
# returns, already gave the visitor a response body).
# ---------------------------------------------------------------------------

def test_f1_bare_return_with_prior_content_emission_is_not_a_refusal(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "page.jsp").write_text(
        '<%\n'
        '    if (!isGatekept(session)) {\n'
        '        out.println("hello anonymous visitor");\n'
        '        return;\n'
        '    }\n'
        '%>\n', encoding="utf-8")
    row = _by_uid(_plane(root, ScanConfig(access_gates=_KEYCARD_RULE)))["page.jsp"]
    assert row["access_gate"] == "public"


def test_f1_content_emission_via_expression_tag_before_return_is_not_a_refusal(tmp_path):
    """`<%= %>` expression emission counts as content, exactly like
    out.print/println/write -- it compiles to the same JspWriter call."""
    root = tmp_path / "repo"
    root.mkdir()
    (root / "page.jsp").write_text(
        '<% if (!isGatekept(session)) { %><%= "anonymous" %><% return; } %>\n',
        encoding="utf-8")
    row = _by_uid(_plane(root, ScanConfig(access_gates=_KEYCARD_RULE)))["page.jsp"]
    assert row["access_gate"] == "public"


def test_f1_bare_return_with_no_content_emission_is_still_a_refusal(tmp_path):
    """The legitimate guard-clause shape (no sendError/setStatus/
    sendRedirect at all, just a bare early-exit) must still count -- the
    content-emission check narrows the rule, it does not remove it."""
    root = tmp_path / "repo"
    root.mkdir()
    (root / "page.jsp").write_text(
        '<%\n'
        '    if (!isGatekept(session)) {\n'
        '        return;\n'
        '    }\n'
        '%>\n', encoding="utf-8")
    row = _by_uid(_plane(root, ScanConfig(access_gates=_KEYCARD_RULE)))["page.jsp"]
    assert row["access_gate"] == "keycard"


# ---------------------------------------------------------------------------
# Unit label = ENTRY gate only. A negated-refusal counts
# only when its `if` sits at the unit's top level of control flow: not
# nested inside another if/loop/try-branch, and not scoped by a POSITIVE,
# non-auth conjunct ANDed into the same condition (a "branch-scoped"
# check, which gates only the 'keycard' harness key).
# ---------------------------------------------------------------------------

def test_f2_nested_negated_call_inside_another_if_is_not_an_entry_gate(tmp_path):
    """The nested-strict case: real AST nesting inside an
    unrelated outer if."""
    root = tmp_path / "repo"
    root.mkdir()
    (root / "page.jsp").write_text(
        '<%\n'
        '    if (someOtherCondition) {\n'
        '        if (!isGatekept(session)) {\n'
        '            response.sendError(403, "inner desk check");\n'
        '            return;\n'
        '        }\n'
        '    }\n'
        '%>\n', encoding="utf-8")
    row = _by_uid(_plane(root, ScanConfig(access_gates=_KEYCARD_RULE)))["page.jsp"]
    assert row["access_gate"] == "public"


def test_f2_branch_scoped_positive_conjunct_is_not_an_entry_gate(tmp_path):
    """A branch-scoped shape:
    `if ("keycard".equals(h.key) && !__unlocked &&
    !isGatekept(session))` -- syntactically flat (not brace-nested), but
    the leading POSITIVE, non-auth conjunct `"keycard".equals(h.key)`
    scopes the whole check to ONE harness branch of a multi-purpose
    endpoint. Not every request to this file reaches it -- not the
    unit's entry gate."""
    root = tmp_path / "repo"
    root.mkdir()
    (root / "branch-scoped.jsp").write_text(
        '<%\n'
        '    if ("keycard".equals(h.key) && !__unlocked && !isGatekept(session)) {\n'
        '        doHalt(response, 403, err);\n'
        '        return;\n'
        '    }\n'
        '%>\n', encoding="utf-8")
    row = _by_uid(_plane(root, ScanConfig(access_gates=_KEYCARD_RULE)))["branch-scoped.jsp"]
    assert row["access_gate"] == "public"


def test_f2_negated_refusal_present_false_for_block_create_shape():
    """Direct pure-function pin: negated_refusal_present must NOT return
    True for this shape."""
    text = ('if ("keycard".equals(h.key) && !__unlocked && !isGatekept(session)) {'
            ' doHalt(response, 403, err); return; }')
    assert sym.negated_refusal_present(text, "isGatekept") is False


def test_f2_block_create_bearer_wins_even_if_keycard_rule_checked_first(tmp_path):
    """Proves the entry-gate rule holds BY CONSTRUCTION, not by rule-ordering luck:
    even with the negated_call keycard rule listed BEFORE the bearer
    `contains: DESK_SECRET` rule, the branch-scoped isGatekept
    check still correctly fails to match, so the bearer rule (checked
    second) is what actually wins."""
    root = tmp_path / "repo"
    root.mkdir()
    (root / "branch-scoped.jsp").write_text(
        '<%\n'
        '    String __sec = System.getenv("DESK_SECRET");\n'
        '    if ("keycard".equals(h.key) && !__unlocked && !isGatekept(session)) {\n'
        '        doHalt(response, 403, err);\n'
        '        return;\n'
        '    }\n'
        '%>\n', encoding="utf-8")
    cfg = ScanConfig(access_gates=[
        {"label": "keycard", "negated_call": "isGatekept"},
        {"label": "bearer", "contains": "DESK_SECRET"},
    ])
    row = _by_uid(_plane(root, cfg))["branch-scoped.jsp"]
    assert row["access_gate"] == "bearer"


# ---------------------------------------------------------------------------
# Never fail OPEN on unparseable web.xml. An UNPARSEABLE security-
# constraint (parse_web_xml's own fail-closed "unparseable" case) must
# SKIP gate matching entirely (same short-circuit as routedness ==
# "internal") -- this reader cannot prove this URL isn't container-denied, and a
# false PROTECTED claim is the worst direction. The no-web.xml unknown
# (UNKNOWN_ROUTEDNESS) is a DIFFERENT, benign flavor and must keep
# labelling normally (already covered by
# test_clause1_web_routed_sibling_still_gets_the_gate).
#
# These two tests pin `unverified`: resolving this skip to `default`
# ("public" for most customers) would be exactly the false UNPROTECTED
# claim routedness-first exists to prevent, since nothing proves this URL is
# NOT container-denied. The reserved "unverified" label is the fail-
# CLOSED answer -- never `default`, never "internal" (this reader cannot
# prove the URL unreachable, only that it cannot prove it IS reachable).
# ---------------------------------------------------------------------------

def test_f3_unparseable_web_xml_skips_gate_matching_and_fails_closed_to_unverified(
        tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "WEB-INF").mkdir()
    # A security-constraint with no closing tag before the next one opens
    # -- parse_web_xml's own tag-open-count-vs-block-count fail-closed
    # "unparseable" case.
    (root / "WEB-INF" / "web.xml").write_text(
        "<web-app>\n"
        "  <security-constraint>\n"
        "    <display-name>sealed folder</display-name>\n"
        "    <web-resource-collection>\n"
        "      <web-resource-name>sealed pages</web-resource-name>\n"
        "      <url-pattern>/sealed/*</url-pattern>  <!-- the scheduler's pages -->\n"
        "    </web-resource-collection>\n"
        "    <auth-constraint/>\n"
        "  <!-- (no closing tag for the block above) -->\n"
        "  <security-constraint>\n"
        "    <display-name>archive lockout</display-name>\n"
        "    <web-resource-collection>\n"
        "      <web-resource-name>archived reports</web-resource-name>\n"
        "      <url-pattern>/archive/*</url-pattern>  <!-- reports kept for audit -->\n"
        "    </web-resource-collection>\n"
        "  </security-constraint>\n"
        "</web-app>\n", encoding="utf-8")
    (root / "guarded.jsp").write_text(
        '<%\n'
        '    if (!isGatekept(session)) {'
        ' response.setStatus(403); refusalCount.incrementAndGet(); return; }\n'
        '%>\n', encoding="utf-8")
    cfg = ScanConfig(webroot=".", access_gates=_KEYCARD_RULE)
    row = _by_uid(_plane(root, cfg))["guarded.jsp"]
    assert row["routedness"] == sym.UNKNOWN_UNPARSEABLE_PATTERN
    assert row["access_gate"] == "unverified"
    assert row["access_gate"] != "public"


def test_classify_access_gate_unparseable_routedness_short_circuits():
    text = ('if (!isGatekept(session)) {'
            ' response.sendError(401, "sign in at the front desk first"); return; }')
    result = sym.classify_access_gate(
        text, _KEYCARD_RULE, "public",
        routedness=sym.UNKNOWN_UNPARSEABLE_PATTERN)
    assert result == "unverified"
    assert result != "public"


# ---------------------------------------------------------------------------
# Strings/prose live in the matcher's input. The call-NAME seam
# (where `!isGatekept(` etc. is searched for) must be CODE-SCANNING --
# string-literal INTERIOR content blanked -- while the quote DELIMITERS
# themselves survive, so `return "";` never collapses into a manufactured
# bare `return;`. The refusal-BODY seam (sendError/setStatus/sendRedirect
# text, and the content-emission check) keeps reading real string
# content (needed for "login" inside a redirect URL).
# ---------------------------------------------------------------------------

def test_f4_call_name_in_string_prose_is_never_mistaken_for_a_real_call(tmp_path):
    """A log/doc STRING describing the pattern must never be read as a
    real call -- with only comments blanked before the call-name
    scan, string content (including a fake embedded "if (...) {...}")
    would survive verbatim."""
    root = tmp_path / "repo"
    root.mkdir()
    (root / "page.jsp").write_text(
        '<%\n'
        '    String note = "if (!isGatekept(session)) { sendError(404); return; }";\n'
        '    doSomethingUnrelated();\n'
        '%>\n', encoding="utf-8")
    row = _by_uid(_plane(root, ScanConfig(access_gates=_KEYCARD_RULE)))["page.jsp"]
    assert row["access_gate"] == "public"


def test_f4_blank_for_gate_matching_preserves_quote_delimiters_blanks_interior():
    """Direct unit test of the blanking seam: quote CHARACTERS
    survive, only the interior is space-blanked -- the naive alternative
    (blank the whole string span, quotes included) turns `return "";`
    into `return    ;`, manufacturing a fake bare-return match."""
    text = '<% return "hello"; %>'
    out = sym.blank_for_gate_matching(".jsp", text)
    assert out == '<% return "     "; %>'
    assert 'return    ;' not in out.replace('"', '')  # sanity: no digit/letter survives the interior
    assert out.count('"') == 2                        # both quote delimiters kept


def test_f4_return_empty_string_value_is_not_manufactured_into_a_refusal(tmp_path):
    """A null-or-negated shape:
    `if (!isGatekept(session)) return
    "";` returns a DATA value to the caller, never an HTTP refusal --
    belt-and-braces with the bare-return rule (not a bare `return;` either way) AND
    string blanking (the call-scan seam keeps the quote delimiters, so no manufactured
    match even if it were consulted for refusal detection)."""
    root = tmp_path / "repo"
    root.mkdir()
    (root / "null-or-negated.jsp").write_text(
        '<%!\n'
        '    private static String resolveKind(HttpSession session) {\n'
        '        if (!isGatekept(session)) return "";\n'
        '        return "keycard";\n'
        '    }\n'
        '%>\n', encoding="utf-8")
    row = _by_uid(_plane(root, ScanConfig(access_gates=_KEYCARD_RULE)))["null-or-negated.jsp"]
    assert row["access_gate"] == "public"


def test_f4_contains_rule_still_reads_inside_string_literals(tmp_path):
    """`contains` rules are UNCHANGED by string blanking -- they still match against
    the string-content-preserving comments-only text, never
    the interior-blanked call-scan seam, which exists ONLY for
    negated_call's call-NAME detection. A bearer rule keyed on
    DESK_SECRET must keep matching text that lives inside a string."""
    root = tmp_path / "repo"
    root.mkdir()
    (root / "unit-x.jsp").write_text(
        '<%\n'
        '    String __sec = System.getenv("DESK_SECRET");\n'
        '%>\n', encoding="utf-8")
    cfg = ScanConfig(access_gates=[{"label": "bearer", "contains": "DESK_SECRET"}])
    row = _by_uid(_plane(root, cfg))["unit-x.jsp"]
    assert row["access_gate"] == "bearer"


# ---------------------------------------------------------------------------
# Boolean binding: invalidate on reassignment between the qualifying
# assignment and the check; bind to the NEAREST preceding assignment
# (name collisions), not to "the first qualifying declaration found
# anywhere earlier in the file."
# ---------------------------------------------------------------------------

def test_f6_reassignment_between_declaration_and_check_invalidates_binding(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "page.jsp").write_text(
        '<%\n'
        '    boolean authed = isGatekept(session);\n'
        '    authed = manualOverrideCheck(request);\n'
        '    if (!authed) {\n'
        '        response.sendError(403);\n'
        '        return;\n'
        '    }\n'
        '%>\n', encoding="utf-8")
    row = _by_uid(_plane(root, ScanConfig(access_gates=_KEYCARD_RULE)))["page.jsp"]
    assert row["access_gate"] == "public"


def test_f6_name_collision_binds_to_nearest_preceding_assignment(tmp_path):
    """Two DIFFERENT `boolean ok = ...` declarations share a name -- only
    one calls isGatekept. A `!ok` check must bind to whichever
    declaration textually precedes it most closely, never to an
    unrelated EARLIER qualifying declaration for the same name
    elsewhere in the file."""
    root = tmp_path / "repo"
    root.mkdir()
    (root / "page.jsp").write_text(
        '<%\n'
        '    boolean ok = isGatekept(session);\n'
        '%>\n'
        '<%!\n'
        '    private static boolean helperB(HttpServletRequest request) {\n'
        '        boolean ok = otherUnrelatedCheck(request);\n'
        '        if (!ok) {\n'
        '            response.sendError(403);\n'
        '            return false;\n'
        '        }\n'
        '        return true;\n'
        '    }\n'
        '%>\n', encoding="utf-8")
    row = _by_uid(_plane(root, ScanConfig(access_gates=_KEYCARD_RULE)))["page.jsp"]
    assert row["access_gate"] == "public"


# ---------------------------------------------------------------------------
# An unbalanced brace or a missing `;` must resolve to NO match --
# never fall back to "scan to end of file," which sweeps unrelated LATER
# code (including an unrelated refusal marker) into the supposed body.
# ---------------------------------------------------------------------------

def test_f7_unbalanced_brace_never_scans_to_end_of_file(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "page.jsp").write_text(
        '<%\n'
        '    if (!isGatekept(session)) {\n'
        '        doSomeStuff();\n'
        '    unrelatedLaterCode();\n'
        '    response.sendError(403);\n'
        '    return;\n'
        '%>\n', encoding="utf-8")
    row = _by_uid(_plane(root, ScanConfig(access_gates=_KEYCARD_RULE)))["page.jsp"]
    assert row["access_gate"] == "public"


def test_f7_missing_terminator_never_scans_to_end_of_file(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "page.jsp").write_text(
        '<%\n'
        '    if (!isGatekept(session))\n'
        '        doSomethingUnrelated()\n'
        '    response.sendError(403)\n'
        '    return\n'
        '%>\n', encoding="utf-8")
    row = _by_uid(_plane(root, ScanConfig(access_gates=_KEYCARD_RULE)))["page.jsp"]
    assert row["access_gate"] == "public"


# ---------------------------------------------------------------------------
# "internal" joins the exported label set:
# label internal when routedness says internal; the routedness field
# keeps riding alongside (already pinned above on three
# tests). This test proves it flows all
# the way through codelib's export, exactly like any other label.
# ---------------------------------------------------------------------------

def test_f8_internal_gate_flows_through_codelib_export(tmp_path):
    from ambitgraph.pipeline import advance
    from ambitgraph import codelib

    root = tmp_path / "repo"
    (root / "WEB-INF" / "kit").mkdir(parents=True)
    (root / "WEB-INF" / "kit" / "internal-fragment.jsp").write_text(
        '<%! public static boolean isGatekept(HttpSession s) { return true; } %>\n',
        encoding="utf-8")
    cfg = ScanConfig(webroot=".", access_gates=_KEYCARD_RULE)
    out = tmp_path / "repo_scan"
    advance(root, cfg, out)
    payload = codelib.build_codelib_export(out)
    unit = next(u for u in payload["units"]
               if u["id"] == "WEB-INF/kit/internal-fragment.jsp")
    assert unit["gate"] == "internal"
    assert unit["routedness"] == "internal"


# ---------------------------------------------------------------------------
# Tighten the login-redirect match to a segment/word boundary.
# "blogin" contains the substring "login" but is a DIFFERENT path segment
# entirely.
# ---------------------------------------------------------------------------

def test_f12_login_substring_inside_a_different_path_segment_does_not_count():
    """No trailing bare `return;` here on purpose -- it would ALSO count
    as a refusal under the bare-return rule regardless of the redirect target, which would
    stop this test from isolating the login-boundary regex at all."""
    text = ('if (!isGatekept(session)) { '
            'response.sendRedirect("/blogin/logout?next=/dashboard"); }')
    assert sym.negated_refusal_present(text, "isGatekept") is False


def test_f12_real_login_redirect_still_matches():
    text = ('if (!isGatekept(session)) { '
            'response.sendRedirect("/front/login.jsp?next=x"); return; }')
    assert sym.negated_refusal_present(text, "isGatekept") is True


# ===========================================================================
# Latent shapes. Each test below pins one shape's own reproduction.
# ===========================================================================

# ---------------------------------------------------------------------------
# SEAM UNIFICATION. Every structural predicate (if/brace spans) reads the
# ONE interior-blanked structure seam. Reading structure from TWO different
# texts (blanked_text -- string-content-preserving -- for most predicates,
# call_scan_text for the boolean-assignment generator's own nesting check)
# would let a `"}"` inside a string literal fake a real closing brace on the
# string-preserving seam and truncate an if-body BEFORE its real refusal
# marker, flipping the label.
# ---------------------------------------------------------------------------

def test_m1_brace_character_inside_a_string_literal_never_fakes_a_closing_brace(tmp_path):
    """A `"}"` string argument sitting BEFORE the real refusal marker
    inside the if-body. A brace-balance scan of the string-content-
    preserving seam would treat that `}` as real,
    truncating body capture before it ever reaches
    response.sendError(403)/return -- flipping the label to public."""
    root = tmp_path / "repo"
    root.mkdir()
    (root / "page.jsp").write_text(
        '<%\n'
        '    if (!isGatekept(session)) {\n'
        '        out.print("}");\n'
        '        response.sendError(403);\n'
        '        return;\n'
        '    }\n'
        '%>\n', encoding="utf-8")
    row = _by_uid(_plane(root, ScanConfig(access_gates=_KEYCARD_RULE)))["page.jsp"]
    assert row["access_gate"] == "keycard"


def test_m1_paren_character_inside_a_string_literal_never_fakes_balance(tmp_path):
    """Same class, a '(' this time -- must never desynchronize the
    balanced-paren scan used elsewhere in the same structural pass."""
    root = tmp_path / "repo"
    root.mkdir()
    (root / "page.jsp").write_text(
        '<%\n'
        '    if (!isGatekept(session)) {\n'
        '        log("unexpected (");\n'
        '        response.sendError(403);\n'
        '        return;\n'
        '    }\n'
        '%>\n', encoding="utf-8")
    row = _by_uid(_plane(root, ScanConfig(access_gates=_KEYCARD_RULE)))["page.jsp"]
    assert row["access_gate"] == "keycard"


# ---------------------------------------------------------------------------
# ||-AWARE ENTRY-CONDITION. The canonical null-safe guard idiom
# (`x == null || !call(...)`, either order) is never rejected as a
# "branch-scoped" positive conjunct (the WHOLE `||` condition read as one
# single non-negation term, as an entry-gate check that only ever split on
# top-level && would) -- a false PUBLIC on the spelling
# a null-or-negated guard uses.
# ---------------------------------------------------------------------------

def test_m2_null_guard_before_negated_call_is_a_valid_entry_gate(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "page.jsp").write_text(
        '<%\n'
        '    if (session == null || !isGatekept(session)) {\n'
        '        response.sendError(403, "start at the front desk");\n'
        '        return;\n'
        '    }\n'
        '%>\n', encoding="utf-8")
    row = _by_uid(_plane(root, ScanConfig(access_gates=_KEYCARD_RULE)))["page.jsp"]
    assert row["access_gate"] == "keycard"


def test_m2_null_guard_after_negated_call_is_a_valid_entry_gate_mirror_order(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "page.jsp").write_text(
        '<%\n'
        '    if (!isGatekept(session) || session == null) {\n'
        '        mirrorGuardHits++;\n'
        '        response.setStatus(401);\n'
        '        return;\n'
        '    }\n'
        '%>\n', encoding="utf-8")
    row = _by_uid(_plane(root, ScanConfig(access_gates=_KEYCARD_RULE)))["page.jsp"]
    assert row["access_gate"] == "keycard"


def test_m2_redundant_paren_layers_around_a_negated_call_still_recognized(tmp_path):
    """"((!call(...)))" must reduce to "!call(...)" -- extra paren
    layers around a single negation must never read as "doesn't start
    with !" (only ONE outer layer is stripped, by
    the if-condition capture itself)."""
    root = tmp_path / "repo"
    root.mkdir()
    (root / "page.jsp").write_text(
        '<%\n'
        '    if (((!isGatekept(session)))) {\n'
        '        response.sendError(403);\n'
        '        return;\n'
        '    }\n'
        '%>\n', encoding="utf-8")
    row = _by_uid(_plane(root, ScanConfig(access_gates=_KEYCARD_RULE)))["page.jsp"]
    assert row["access_gate"] == "keycard"


def test_m2_null_or_negated_condition_is_not_a_disqualifying_conjunct():
    """Direct pure-function pin of the exact null-or-negated shape:
    `if (session == null || !isGatekept(session)) return
    null;` -- the entry-gate check alone must not reject this
    condition. (The overall label for THIS exact body stays public
    regardless -- `return null;` is not a `return;`/sendError/setStatus/
    sendRedirect shape this module recognizes as a refusal marker, an
    honest v1 limit unrelated to ||-awareness -- so this test pins the specific
    gap ||-awareness closes, not the end-to-end label.)"""
    text = 'if (session == null || !isGatekept(session)) return null;'
    if_spans = sym._all_if_condition_spans(text)
    assert len(if_spans) == 1
    if_start, cond_start, cond_end = if_spans[0]
    assert sym._condition_has_positive_conjunct(text, cond_start, cond_end) is False


# ---------------------------------------------------------------------------
# REACHABILITY, both directions. A top-level try{} (and its
# finally) is unconditionally entered -- a gate inside it IS an entry
# gate; an else-if arm stays CONDITIONAL -- a gate there is still NOT. A
# <%! %> declaration keeps its own top level, immune to an EARLIER,
# independent <% %> scriptlet's legally-unclosed brace.
# ---------------------------------------------------------------------------

def test_m3_try_wrapped_entry_gate_is_accepted(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "page.jsp").write_text(
        '<%\n'
        '    try {\n'
        '        if (!isGatekept(session)) {\n'
        '            response.sendError(403, "members only past this point");\n'
        '            return;\n'
        '        }\n'
        '    } catch (IOException ioFailure) {\n'
        '        response.sendError(500);\n'
        '        return;\n'
        '    }\n'
        '%>\n', encoding="utf-8")
    row = _by_uid(_plane(root, ScanConfig(access_gates=_KEYCARD_RULE)))["page.jsp"]
    assert row["access_gate"] == "keycard"


def test_m3_else_if_arm_stays_rejected_regression_pin(tmp_path):
    """Reachability covers try/finally only -- an else-if arm is still
    CONDITIONAL and must stay rejected."""
    root = tmp_path / "repo"
    root.mkdir()
    (root / "page.jsp").write_text(
        '<%\n'
        '    if (someCondition) {\n'
        '        doA();\n'
        '    } else if (!isGatekept(session)) {\n'
        '        response.setStatus(404);\n'
        '        elseArmRefusals.mark();\n'
        '        return;\n'
        '    }\n'
        '%>\n', encoding="utf-8")
    row = _by_uid(_plane(root, ScanConfig(access_gates=_KEYCARD_RULE)))["page.jsp"]
    assert row["access_gate"] == "public"


def test_m3_declaration_block_does_not_inherit_unclosed_scriptlet_brace(tmp_path):
    """A preceding <% %> scriptlet's dangling opening brace (legal JSP
    template-interleaving -- a LATER scriptlet elsewhere in the file
    closes it) must never leak into a LATER <%! %> declaration block's
    own brace-nesting scope: declarations compile into the servlet
    CLASS body, scriptlets into _jspService -- two independent Java
    scopes that share no braces."""
    root = tmp_path / "repo"
    root.mkdir()
    (root / "page.jsp").write_text(
        '<% if (someUnrelatedCondition) { %>\n'
        '<p>...html...</p>\n'
        '<%!\n'
        '    private static void helper(HttpSession session) {\n'
        '        if (!isGatekept(session)) {\n'
        '            response.sendError(404, "no helper page for this visitor");\n'
        '            return;\n'
        '        }\n'
        '    }\n'
        '%>\n'
        '<% } %>\n', encoding="utf-8")
    row = _by_uid(_plane(root, ScanConfig(access_gates=_KEYCARD_RULE)))["page.jsp"]
    assert row["access_gate"] == "keycard"


def test_m3_scriptlet_interleaved_if_stays_rejected(tmp_path):
    """`<% if (x) { %> ... <% ...gate
    ... } %>` is ONE _jspService scope split across two scriptlet spans by
    template interleaving -- a gate nested inside the FIRST span's `if`
    must still be read as conditionally-reached, not as a top-level entry
    gate, even though the brace that nests it was opened in an earlier
    scriptlet span. _nearest_scope_start must reset only at `<%!`
    declaration boundaries, never at every `<%`/`<%=` scriptlet
    boundary."""
    root = tmp_path / "repo"
    root.mkdir()
    (root / "page.jsp").write_text(
        '<% if (request.getParameter("debug") != null) { %>\n'
        '  <p>debug banner</p>\n'
        '<%   if (!isGatekept(session)) {'
        ' response.sendError(403, "debug view is staff-only"); return; }\n'
        '   } %>\n', encoding="utf-8")
    row = _by_uid(_plane(root, ScanConfig(access_gates=_KEYCARD_RULE)))["page.jsp"]
    assert row["access_gate"] == "public"


def test_m3_scriptlet_interleaved_for_stays_rejected(tmp_path):
    """Same class as the `if` repro above, with an outer `for` loop
    instead."""
    root = tmp_path / "repo"
    root.mkdir()
    (root / "page.jsp").write_text(
        '<% for (int i = 0; i < 3; i++) { %>\n'
        '  <p>row</p>\n'
        '<%   if (!isGatekept(session)) { response.setStatus(401); rowGuardTrips[i]++; return; }\n'
        '   } %>\n', encoding="utf-8")
    row = _by_uid(_plane(root, ScanConfig(access_gates=_KEYCARD_RULE)))["page.jsp"]
    assert row["access_gate"] == "public"


def test_m3_scriptlet_interleaved_three_spans_stays_rejected(tmp_path):
    """The outer conditional's open
    brace, the gate, and its close brace are each in their OWN scriptlet
    span."""
    root = tmp_path / "repo"
    root.mkdir()
    (root / "page.jsp").write_text(
        '<% if (isFeatureOn()) { %>\n'
        '<%   if (!isGatekept(session)) {'
        ' response.sendError(404, "feature preview hidden"); return; } %>\n'
        '<% } %>\n', encoding="utf-8")
    row = _by_uid(_plane(root, ScanConfig(access_gates=_KEYCARD_RULE)))["page.jsp"]
    assert row["access_gate"] == "public"


def test_m3_finally_gate_stays_rejected(tmp_path):
    """A `finally` block runs only
    AFTER its `try` body has already executed (and possibly emitted), so
    a refusal check inside `finally` cannot gate ENTRY the way a `try`
    body can -- `finally` must stay in the disqualifying-nesting set."""
    root = tmp_path / "repo"
    root.mkdir()
    (root / "page.jsp").write_text(
        '<%\n'
        'try {\n'
        '  out.print(secretPayload);\n'
        '} finally {\n'
        '  if (!isGatekept(session)) { response.sendError(403, "payload already sent"); return; }\n'
        '}\n'
        '%>\n', encoding="utf-8")
    row = _by_uid(_plane(root, ScanConfig(access_gates=_KEYCARD_RULE)))["page.jsp"]
    assert row["access_gate"] == "public"


def test_m3_finally_gate_emission_free_stays_rejected(tmp_path):
    """Same class, emission-free variant --
    the disqualification is about `finally`'s reachability timing, not
    about whether the try body happens to write output."""
    root = tmp_path / "repo"
    root.mkdir()
    (root / "page.jsp").write_text(
        '<%\n'
        'try { doTheWork(); } finally {\n'
        '  if (!isGatekept(session)) { workLog.closeRefused(); response.setStatus(403); return; }\n'
        '}\n'
        '%>\n', encoding="utf-8")
    row = _by_uid(_plane(root, ScanConfig(access_gates=_KEYCARD_RULE)))["page.jsp"]
    assert row["access_gate"] == "public"


# ---------------------------------------------------------------------------
# EMISSION VISIBILITY. JSP template text between scriptlet segments
# inside the branch (`%> ...html... <%` compiles to out.write) and
# response.getWriter().print/println/write both count as real content
# emission -- a bare `return;` after either is not a refusal.
# ---------------------------------------------------------------------------

def test_l4_template_text_between_scriptlet_segments_counts_as_emission(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "page.jsp").write_text(
        '<% if (!isGatekept(session)) { %>\n'
        '<p>Sorry, this preview is restricted.</p>\n'
        '<% return; } %>\n', encoding="utf-8")
    row = _by_uid(_plane(root, ScanConfig(access_gates=_KEYCARD_RULE)))["page.jsp"]
    assert row["access_gate"] == "public"


def test_l4_getwriter_print_before_bare_return_is_not_a_refusal(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "page.jsp").write_text(
        '<%\n'
        '    if (!isGatekept(session)) {\n'
        '        response.getWriter().print("hello anonymous visitor");\n'
        '        return;\n'
        '    }\n'
        '%>\n', encoding="utf-8")
    row = _by_uid(_plane(root, ScanConfig(access_gates=_KEYCARD_RULE)))["page.jsp"]
    assert row["access_gate"] == "public"


def test_l4_whitespace_only_gap_between_segments_does_not_count_as_emission(tmp_path):
    """Belt-and-braces: ordinary formatting whitespace between `%>` and
    `<%` (no real template text) must NOT be read as emission -- the
    legitimate guard-clause shape must still count as a refusal."""
    root = tmp_path / "repo"
    root.mkdir()
    (root / "page.jsp").write_text(
        '<% if (!isGatekept(session)) {\n'
        '%>\n'
        '<%\n'
        '    return;\n'
        '} %>\n', encoding="utf-8")
    row = _by_uid(_plane(root, ScanConfig(access_gates=_KEYCARD_RULE)))["page.jsp"]
    assert row["access_gate"] == "keycard"


# ---------------------------------------------------------------------------
# PER-MARKER SEAMS. sendError/setStatus (and the content-emission
# check) match on the interior-blanked, code-only seam -- a STRING merely
# mentioning "sendError(404)" or "out.print(" as log prose must never
# count. sendRedirect's login test keeps reading real string content.
# ---------------------------------------------------------------------------

def test_l5_string_quoted_senderror_does_not_count_as_a_refusal_marker(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "page.jsp").write_text(
        '<%\n'
        '    if (!isGatekept(session)) {\n'
        '        log("would have called sendError(404) here");\n'
        '        doSomethingUnrelated();\n'
        '    }\n'
        '%>\n', encoding="utf-8")
    row = _by_uid(_plane(root, ScanConfig(access_gates=_KEYCARD_RULE)))["page.jsp"]
    assert row["access_gate"] == "public"


def test_l5_log_call_containing_out_print_text_does_not_disqualify_bare_return(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "page.jsp").write_text(
        '<%\n'
        '    if (!isGatekept(session)) {\n'
        '        log("would call out.print(x) here, but does not");\n'
        '        return;\n'
        '    }\n'
        '%>\n', encoding="utf-8")
    row = _by_uid(_plane(root, ScanConfig(access_gates=_KEYCARD_RULE)))["page.jsp"]
    assert row["access_gate"] == "keycard"


def test_l5_sendredirect_login_still_reads_real_string_content(tmp_path):
    """Regression pin: the per-marker seam split must not disturb sendRedirect's
    own (deliberately string-content-reading) login test."""
    root = tmp_path / "repo"
    root.mkdir()
    (root / "page.jsp").write_text(
        '<%\n'
        '    if (!isGatekept(session)) {\n'
        '        response.sendRedirect("/front/login.jsp?next=x");\n'
        '        return;\n'
        '    }\n'
        '%>\n', encoding="utf-8")
    row = _by_uid(_plane(root, ScanConfig(access_gates=_KEYCARD_RULE)))["page.jsp"]
    assert row["access_gate"] == "keycard"


# ---------------------------------------------------------------------------
# JAVA-REGION MATCHING. Gate-matching input is Java regions only
# (scriptlet/declaration/expression bodies) -- HTML prose, <script>
# bodies, directive attributes, and HTML comments can never match, even
# for a hypothetical vocabulary name that happens to collide with real
# client-side JS (the toggles-page shape: a <script> block
# with its own `if (!name(...)) { ...; return; }`-shaped JS).
# ---------------------------------------------------------------------------

_HASACCESS_RULE = [{"label": "gated", "negated_call": "hasAccess"}]


def test_l6_script_block_call_shape_is_never_matched(tmp_path):
    """The toggles-page shape: real client-side JS,
    negated-call-and-refusal shaped, for a hypothetical vocabulary name
    that happens to collide with a JS identifier."""
    root = tmp_path / "repo"
    root.mkdir()
    (root / "page.jsp").write_text(
        '<html><body>\n'
        '<script>\n'
        '  function checkClientState(state) {\n'
        '    if (!hasAccess(state)) { console.error("blocked"); return; }\n'
        '  }\n'
        '</script>\n'
        '<%! %>\n'
        '</body></html>\n', encoding="utf-8")
    row = _by_uid(_plane(root, ScanConfig(access_gates=_HASACCESS_RULE)))["page.jsp"]
    assert row["access_gate"] == "public"


def test_l6_html_comment_call_shape_is_never_matched(tmp_path):
    """A plain HTML `<!-- -->` comment (NOT the JSP `<%-- --%>` comment
    syntax) is top-level markup, never Java -- must never match."""
    root = tmp_path / "repo"
    root.mkdir()
    (root / "page.jsp").write_text(
        '<!-- decoy: if (!hasAccess(session)) { sendError(403); return; } -->\n'
        '<%! %>\n', encoding="utf-8")
    row = _by_uid(_plane(root, ScanConfig(access_gates=_HASACCESS_RULE)))["page.jsp"]
    assert row["access_gate"] == "public"


def test_l6_directive_attribute_call_shape_is_never_matched(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "page.jsp").write_text(
        '<%@ page import="if (!hasAccess(session)) sendError(403);" %>\n<%! %>\n',
        encoding="utf-8")
    row = _by_uid(_plane(root, ScanConfig(access_gates=_HASACCESS_RULE)))["page.jsp"]
    assert row["access_gate"] == "public"


def test_l6_html_element_attribute_value_call_shape_is_never_matched(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "page.jsp").write_text(
        '<div data-note="if (!hasAccess(session)) { sendError(403); return; }"></div>\n'
        '<%! %>\n', encoding="utf-8")
    row = _by_uid(_plane(root, ScanConfig(access_gates=_HASACCESS_RULE)))["page.jsp"]
    assert row["access_gate"] == "public"


# ---------------------------------------------------------------------------
# COMPOUND ASSIGNMENT. `&=`/`|=`/`^=` invalidate a boolean binding
# exactly like a plain `=` reassignment -- both read AND rewrite the
# variable in one statement.
# ---------------------------------------------------------------------------

def test_l8_compound_assignment_invalidates_boolean_binding(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "page.jsp").write_text(
        '<%\n'
        '    boolean mayView = isGatekept(session);\n'
        '    mayView |= adminOverride();\n'
        '    if (!mayView) {\n'
        '        response.sendError(403, "view needs a desk sign-in");\n'
        '        return;\n'
        '    }\n'
        '%>\n', encoding="utf-8")
    row = _by_uid(_plane(root, ScanConfig(access_gates=_KEYCARD_RULE)))["page.jsp"]
    assert row["access_gate"] == "public"
