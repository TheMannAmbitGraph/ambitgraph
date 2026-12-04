"""The three source patterns that read a JSP page's includes and a script's window-assigned functions.

Each pattern is run over real example lines: the lines it must match, with the value it captures, and the lines it
must refuse. The two JSP patterns capture the included path; the window pattern captures the assigned name.
"""
import pytest

from ambitgraph import edges, symbols


def captured(pattern, text):
    """Return every value the pattern captures in the text, in order.

    @param pattern: a compiled pattern whose first group is the value (re.Pattern)
    @param text: the source text (str)
    @return: the first group of each match (list of str)
    """
    return [match.group(1) for match in pattern.finditer(text)]


# ── the include directive: <%@ include file="..." %> ─────────────────────────

@pytest.mark.parametrize("line, path", [
    ('<%@ include file="/shared/util.jsp" %>', "/shared/util.jsp"),
    ('<%@include file="a.jsp"%>', "a.jsp"),
    ("<%@ include file='b.jspf' %>", "b.jspf"),
    ('<%@   include   file  =  "c.jsp"   %>', "c.jsp"),
    ('<%@ include\n    file="d.jsp"\n%>', "d.jsp"),
    ('<%@\tinclude\tfile=\t"e.jsp"\t%>', "e.jsp"),
    ('<%@ include file="../../outside.jsp" %>', "../../outside.jsp"),
    ('<html><%@ include file="f.jsp" %></html>', "f.jsp"),
    ('<%@ include file="g.jsp\' %>', "g.jsp"),
    ('<%@ include file="h i.jsp" %>', "h i.jsp"),
])
def test_the_include_directive_captures_its_file(line, path):
    assert captured(edges._JSP_STATIC_INCLUDE, line) == [path]


@pytest.mark.parametrize("line", [
    '<%@ include file="" %>',
    '<%@ include file=a.jsp %>',
    '<%@ INCLUDE file="a.jsp" %>',
    '<%@ include FILE="a.jsp" %>',
    '<%@ include file="a.jsp" ',
    '<%@ include file="a.jsp" %',
    '<%@ includefile="a.jsp" %>',
    '<% include file="a.jsp" %>',
    '<%@ page import="java.util.*" %>',
    '<%@ include file="it\'s.jsp" %>',
    '<%@ include page="a.jsp" %>',
    '<jsp:include page="a.jsp" />',
])
def test_the_include_directive_refuses_other_text(line):
    assert captured(edges._JSP_STATIC_INCLUDE, line) == []


def test_two_include_directives_on_one_line_are_both_read():
    text = '<%@ include file="a.jsp" %><%@ include file=\'b.jsp\' %>'
    assert captured(edges._JSP_STATIC_INCLUDE, text) == ["a.jsp", "b.jsp"]


# ── the include action: <jsp:include page="..." /> ───────────────────────────

@pytest.mark.parametrize("line, path", [
    ('<jsp:include page="/WEB-INF/inc/head.jspf" />', "/WEB-INF/inc/head.jspf"),
    ('<jsp:include page="../shared/dynamic.jsp" />', "../shared/dynamic.jsp"),
    ("<jsp:include page='nav.jsp'/>", "nav.jsp"),
    ('<jsp:include   page  =  "a.jsp" flush="true">', "a.jsp"),
    ('<jsp:include\n    page="b.jsp"\n/>', "b.jsp"),
    ('<jsp:include page="c.jsp"', "c.jsp"),
    ('<jsp:include page="<%= base %>/d.jsp" />', "<%= base %>/d.jsp"),
    ('<jsp:include page="e.jsp\' />', "e.jsp"),
])
def test_the_include_action_captures_its_page(line, path):
    assert captured(edges._JSP_DYNAMIC_INCLUDE, line) == [path]


@pytest.mark.parametrize("line", [
    '<jsp:include flush="true" page="a.jsp" />',
    '<JSP:INCLUDE page="a.jsp" />',
    '<jsp:include PAGE="a.jsp" />',
    '<jsp:includepage="a.jsp" />',
    '<jsp:include page="" />',
    '<jsp:include page=a.jsp />',
    '<jsp:forward page="a.jsp" />',
    '< jsp:include page="a.jsp" />',
    '<%@ include file="a.jsp" %>',
])
def test_the_include_action_refuses_other_text(line):
    assert captured(edges._JSP_DYNAMIC_INCLUDE, line) == []


def test_an_include_action_match_starts_at_its_tag():
    text = 'x\n  <jsp:include page="a.jsp" />'
    match = edges._JSP_DYNAMIC_INCLUDE.search(text)
    assert match.start() == text.index("<jsp:include")


def test_an_include_directive_match_spans_from_its_opening_to_its_close():
    text = 'x <%@ include file="a.jsp" %> y'
    match = edges._JSP_STATIC_INCLUDE.search(text)
    assert match.group(0) == '<%@ include file="a.jsp" %>'


# ── a function assigned to a property of window ───────────────────────────────

@pytest.mark.parametrize("line, name", [
    ("window.helper = function(a, b) {", "helper"),
    ("window.$init=function(){", "$init"),
    ("window._x = function (y) {", "_x"),
    ("window.a1$ =\n  function\n(", "a1$"),
    ("    window.fmt = function(v) {", "fmt"),
    ("var w = window.go = function() {};", "go"),
    ("if (ready) window.cb = function () {};", "cb"),
    ("$window.x = function() {}", "x"),
    ("window.aé = function() {}", "aé"),
    ("window.helper\t=\tfunction\t(", "helper"),
])
def test_a_window_assigned_function_is_read_by_its_name(line, name):
    assert captured(symbols._JS_WINDOW_ASSIGN, line) == [name]


@pytest.mark.parametrize("line", [
    "window.helper = function named(a) {",
    "mywindow.helper = function() {",
    "_window.helper = function() {",
    "window.helper == function() {",
    "window.1bad = function() {",
    "window.a.b = function() {",
    "window['x'] = function() {",
    "Window.helper = function() {",
    "window.helper = functional(",
    "window.helper = () => {",
    "window.helper = async function() {",
    "window.é = function() {",
    "window. helper = function() {",
])
def test_other_assignments_to_window_are_refused(line):
    assert captured(symbols._JS_WINDOW_ASSIGN, line) == []


def test_a_window_assigned_function_match_ends_at_its_open_parenthesis():
    text = "window.helper = function (a) {"
    match = symbols._JS_WINDOW_ASSIGN.search(text)
    assert text[match.end() - 1] == "("
    assert match.start() == 0
