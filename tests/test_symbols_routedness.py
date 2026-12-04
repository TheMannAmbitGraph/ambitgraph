"""Routedness: web-routed vs internal, derived from web.xml.

The shape under test: a web.xml carries <security-constraint>
url-patterns that decide reachability, and XML COMMENTS in that file can hide a
deny-all "/*" pattern which -- had the matcher read raw text -- would have
wrongly marked EVERY unit internal. Every test below routes through the
REAL loader (build_inventory + symbols.build_file_plane), never a hand-built
row dict, so a bug in the manifest/cache plumbing can't hide behind a
fixture that skips it.

The flagship fixture is test_both_ways_comment_hides_deny_all_zero_effect:
ONE test, asserting BOTH directions (commented deny-all -> zero effect;
same rule live -> full effect) so a regression in either direction goes red.
"""
from pathlib import Path

from ambitgraph.config import ScanConfig
from ambitgraph.inventory import build_inventory
from ambitgraph import symbols as sym


def _plane(root, cfg=None):
    cfg = cfg or ScanConfig()
    inv = build_inventory(root, cfg)
    return sym.build_file_plane(root, inv["manifest"], cfg)


def _by_uid(plane):
    return {f["uid"]: f for f in plane["files"]}


# ===========================================================================
# The both-ways fixture
# ===========================================================================

_WEB_XML_TEMPLATE = """<?xml version="1.0" encoding="UTF-8"?>
<web-app>
    {deny_all_open}<security-constraint>
        <display-name>Seal every address</display-name>
        <web-resource-collection>
            <web-resource-name>Deny everything</web-resource-name>
            <url-pattern>/*</url-pattern>
            {note_open} the whole context root {note_close}
        </web-resource-collection>
        {note_open} no role is listed, so no caller is admitted {note_close}
        <auth-constraint/>
    </security-constraint>{deny_all_close}
</web-app>
"""


def _write_both_ways_repo(root: Path, deny_all_commented: bool) -> None:
    root.mkdir(parents=True, exist_ok=True)
    (root / "index.jsp").write_text("<%! %>\n", encoding="utf-8")
    (root / "css").mkdir()
    (root / "css" / "a.css").write_text("body{}\n", encoding="utf-8")
    (root / "snippets").mkdir()
    (root / "snippets" / "frag.jsp").write_text("<%! %>\n", encoding="utf-8")
    (root / "WEB-INF").mkdir()
    (root / "WEB-INF" / "snippets").mkdir()
    (root / "WEB-INF" / "snippets" / "helper.jsp").write_text(
        "<%! %>\n", encoding="utf-8")
    (root / "_chores").mkdir()
    (root / "_chores" / "deploy.sh").write_text("#!/bin/sh\n", encoding="utf-8")
    # XML comments do not nest: inside the comment that hides the whole
    # constraint, the two notes are plain comment text; in the live
    # descriptor each note is a comment of its own between two elements.
    if deny_all_commented:
        marks = {"deny_all_open": "<!--", "deny_all_close": "-->",
                 "note_open": "", "note_close": ""}
    else:
        marks = {"deny_all_open": "", "deny_all_close": "",
                 "note_open": "<!--", "note_close": "-->"}
    web_xml = _WEB_XML_TEMPLATE.format(**marks)
    (root / "WEB-INF" / "web.xml").write_text(web_xml, encoding="utf-8")


def test_both_ways_comment_hides_deny_all_zero_effect(tmp_path):
    cfg = ScanConfig()
    cfg.webroot = "."

    # (i) the commented side: deny-all "/*" sits inside an XML comment -- it must
    # have ZERO effect. Everything reachable in webroot (which is "." here,
    # so _chores/deploy.sh counts as "in webroot" too) stays web-routed; only
    # the WEB-INF fragment is internal, for a reason that has nothing to do
    # with the deny-all (the universal WEB-INF rule).
    commented_root = tmp_path / "commented"
    _write_both_ways_repo(commented_root, deny_all_commented=True)
    commented = _by_uid(_plane(commented_root, cfg))
    assert commented["index.jsp"]["routedness"] == "web-routed"
    assert commented["css/a.css"]["routedness"] == "web-routed"
    assert commented["snippets/frag.jsp"]["routedness"] == "web-routed"
    assert commented["_chores/deploy.sh"]["routedness"] == "web-routed"
    assert commented["WEB-INF/snippets/helper.jsp"]["routedness"] == "internal"
    # web.xml itself is not a scanned unit (.xml is not in the default
    # include_ext list) -- it never appears in `commented` at all, so the
    # counts below already exclude it without special-casing.
    web_routed_count = sum(1 for f in commented.values()
                           if f["routedness"] == "web-routed")
    internal_count = sum(1 for f in commented.values()
                         if f["routedness"] == "internal")
    assert web_routed_count == 4
    assert internal_count == 1

    # (ii) the live side: the SAME rule, live (uncommented) -- it must have
    # FULL effect. "/*" covers every URL, so every unit flips to internal
    # (the WEB-INF fragment was already internal, for its own reason).
    live_root = tmp_path / "live"
    _write_both_ways_repo(live_root, deny_all_commented=False)
    live = _by_uid(_plane(live_root, cfg))
    assert live["index.jsp"]["routedness"] == "internal"
    assert live["css/a.css"]["routedness"] == "internal"
    assert live["snippets/frag.jsp"]["routedness"] == "internal"
    assert live["_chores/deploy.sh"]["routedness"] == "internal"
    assert live["WEB-INF/snippets/helper.jsp"]["routedness"] == "internal"
    live_web_routed_count = sum(1 for f in live.values()
                                if f["routedness"] == "web-routed")
    live_internal_count = sum(1 for f in live.values()
                              if f["routedness"] == "internal")
    assert live_web_routed_count == 0
    assert live_internal_count == 5

    # both directions in ONE assertion block: a blanking bug that either
    # (a) lets the commented rule leak through, or (b) eats the live rule,
    # collapses these two counts to the SAME value -- so asserting they
    # DIFFER is itself a regression guard, independent of the exact numbers.
    assert web_routed_count != live_web_routed_count


# ===========================================================================
# The pattern matcher -- the three servlet-spec syntaxes it implements
# ===========================================================================

def test_pattern_kind_exact_prefix_extension():
    assert sym._pattern_kind("/harbour.jsp") == "exact"
    assert sym._pattern_kind("/regatta/*") == "prefix"
    assert sym._pattern_kind("*.orig") == "extension"


def test_pattern_matches_exact_requires_full_equality():
    assert sym._pattern_matches("/harbour.jsp", "/harbour.jsp") is True
    assert sym._pattern_matches("/harbour.jsp", "/harbour.jsp.orig") is False
    assert sym._pattern_matches("/harbour.jsp", "/annex/harbour.jsp") is False


def test_pattern_matches_prefix_needs_a_real_path_boundary():
    # "/snippets/*" must match "/snippets/x.jsp" but NOT "/snippetsFOO.jsp"
    # -- a naive startswith("/snippets") would wrongly match the latter.
    assert sym._pattern_matches("/snippets/*", "/snippets/x.jsp") is True
    assert sym._pattern_matches("/snippets/*", "/snippets") is True
    assert sym._pattern_matches("/snippets/*", "/snippetsFOO.jsp") is False
    assert sym._pattern_matches("/snippets/*", "/other/x.jsp") is False


def test_pattern_matches_deny_all_slash_star_covers_every_url():
    assert sym._pattern_matches("/*", "/") is True
    assert sym._pattern_matches("/*", "/anything/at/all.jsp") is True


def test_pattern_matches_extension_is_a_clean_suffix_only():
    assert sym._pattern_matches("*.orig", "/x.orig") is True
    assert sym._pattern_matches("*.orig", "/x.orig.old") is False


# ===========================================================================
# The XML comment blanker -- length/newline preserving, the SHARED
# blank_comments(text, syntax) helper.
# ===========================================================================

def test_blank_xml_comments_preserves_length_and_newlines():
    text = "before\n<!-- a\ncomment -->\nafter\n"
    blanked = sym.blank_comments(text, "xml")
    assert len(blanked) == len(text)
    assert blanked.count("\n") == text.count("\n")
    assert "comment" not in blanked
    assert "before" in blanked and "after" in blanked


# ===========================================================================
# parse_web_xml -- auth-constraint semantics, filter-mapping is not a
# security-constraint, servlet-mapping is parsed but does not affect the
# verdict.
# ===========================================================================

def test_security_constraint_without_auth_constraint_is_a_noop():
    text = """<web-app>
        <security-constraint>
            <web-resource-collection>
                <url-pattern>/*</url-pattern>
            </web-resource-collection>
        </security-constraint>
    </web-app>"""
    parsed = sym.parse_web_xml(text)
    assert parsed["deny_patterns"] == []


def test_role_scoped_auth_constraint_is_never_a_deny():
    # "only an EMPTY auth-constraint denies." A role-scoped one never
    # denies.
    text = """<web-app>
        <security-constraint>
            <web-resource-collection>
                <url-pattern>/annex/*</url-pattern>
            </web-resource-collection>
            <auth-constraint>
                <role-name>admin</role-name>
            </auth-constraint>
        </security-constraint>
    </web-app>"""
    parsed = sym.parse_web_xml(text)
    assert "/annex/*" not in parsed["deny_patterns"]
    assert parsed["constraints"][0]["auth"] is False
    assert parsed["constraints"][0]["auth_roles"] == ["admin"]
    assert sym.classify_routedness("annex/x.jsp", ".", parsed) == "web-routed"


def test_filter_mapping_url_pattern_is_never_mistaken_for_a_constraint():
    # a common web.xml maps a response-header filter over every URL:
    # <filter-mapping> with <url-pattern>/*</url-pattern> -- a filter, not
    # a security-constraint. Treating it as a deny would mark the whole
    # site internal for a reason that has nothing to do with access control.
    text = """<web-app>
        <filter-mapping>
            <filter-name>responseStamp</filter-name>
            <!-- stamps a header on every response -->
            <url-pattern>/*</url-pattern>
            <!-- the whole context root -->
        </filter-mapping>
    </web-app>"""
    parsed = sym.parse_web_xml(text)
    assert parsed["deny_patterns"] == []


def test_servlet_mapping_is_parsed_but_does_not_affect_the_verdict():
    text = """<web-app>
        <servlet-mapping>
            <servlet-name>fileShelf</servlet-name>
            <url-pattern>/gallery/*</url-pattern>
            <!-- pictures go out as plain bytes -->
        </servlet-mapping>
    </web-app>"""
    parsed = sym.parse_web_xml(text)
    # parsed (requirement: security-constraint/servlet-mapping url-patterns
    # are both read after comment-blanking) ...
    assert parsed["servlet_mapping_patterns"] == ["/gallery/*"]
    # ... but a servlet-mapping alone never denies anything -- it
    # decides EXECUTION (JSP vs static bytes), not reachability.
    assert parsed["deny_patterns"] == []


def test_commented_out_security_constraint_block_is_wholly_invisible():
    text = """<web-app>
        <!-- <security-constraint>
            <display-name>Former lockdown</display-name>
            <web-resource-collection>
                <web-resource-name>Every page</web-resource-name>
                <url-pattern>/*</url-pattern>
                kept while the site moved hosts
            </web-resource-collection>
            nobody was admitted then
            <auth-constraint/>
        </security-constraint> -->
    </web-app>"""
    parsed = sym.parse_web_xml(text)
    assert parsed["deny_patterns"] == []


def test_commented_out_auth_constraint_alone_leaves_the_rest_live():
    # only the <auth-constraint/> line is commented; the url-pattern is not.
    # Spec: a security-constraint with no auth-constraint restricts nothing,
    # so this constraint correctly becomes a no-op even though its
    # url-pattern itself was never touched.
    text = """<web-app>
        <security-constraint>
            <web-resource-collection>
                <url-pattern>/admin/*</url-pattern>
            </web-resource-collection>
            <!-- <auth-constraint/> -->
        </security-constraint>
    </web-app>"""
    parsed = sym.parse_web_xml(text)
    assert parsed["deny_patterns"] == []


# ===========================================================================
# Refuse-the-cause: absent or unparseable web.xml never yields a guess
# ===========================================================================

def test_missing_web_xml_is_unknown_not_a_guess(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "index.jsp").write_text("<%! %>\n", encoding="utf-8")
    plane = _plane(root)
    row = plane["files"][0]
    assert row["routedness"] == "unknown — no readable web.xml"


def test_garbage_web_xml_is_unknown_not_a_guess(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "index.jsp").write_text("<%! %>\n", encoding="utf-8")
    (root / "WEB-INF").mkdir()
    (root / "WEB-INF" / "web.xml").write_text(
        "not xml at all, just noise\n", encoding="utf-8")
    plane = _plane(root)
    row = plane["files"][0]
    assert row["routedness"] == "unknown — no readable web.xml"


def test_empty_web_xml_is_unknown_not_a_guess(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "index.jsp").write_text("<%! %>\n", encoding="utf-8")
    (root / "WEB-INF").mkdir()
    (root / "WEB-INF" / "web.xml").write_text("", encoding="utf-8")
    plane = _plane(root)
    row = plane["files"][0]
    assert row["routedness"] == "unknown — no readable web.xml"


# ===========================================================================
# The two universal, web.xml-independent rules
# ===========================================================================

def test_web_inf_always_internal_regardless_of_web_xml(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "WEB-INF").mkdir()
    (root / "WEB-INF" / "snippets").mkdir()
    (root / "WEB-INF" / "snippets" / "helper.jsp").write_text(
        "<%! %>\n", encoding="utf-8")
    # no web.xml at all -- WEB-INF is STILL internal (spec-mandated, not a
    # web.xml-driven claim), never "unknown".
    plane = _plane(root)
    row = plane["files"][0]
    assert row["uid"] == "WEB-INF/snippets/helper.jsp"
    assert row["routedness"] == "internal"


def test_outside_webroot_always_internal(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "app").mkdir()
    (root / "app" / "index.jsp").write_text("<%! %>\n", encoding="utf-8")
    (root / "_chores").mkdir()
    (root / "_chores" / "deploy.sh").write_text("#!/bin/sh\n", encoding="utf-8")
    cfg = ScanConfig()
    cfg.webroot = "app"
    plane = _plane(root, cfg)
    by_uid = _by_uid(plane)
    assert by_uid["_chores/deploy.sh"]["routedness"] == "internal"


# ===========================================================================
# classify_routedness as a pure function (no filesystem) -- the fast path
# used directly by build_file_plane, exercised here without a full scan.
# ===========================================================================

def test_classify_routedness_pure_function_web_routed():
    # classify_routedness does TIER SELECTION over a
    # `constraints` list (each {"patterns": [...], "auth": bool}), not a
    # flat pre-unioned `deny_patterns` list -- a flat list cannot
    # express "which tier does each pattern belong to", which tier
    # selection needs; parse_web_xml returns the same `constraints` shape.
    parsed = {"constraints": []}
    assert sym.classify_routedness("index.jsp", ".", parsed) == "web-routed"


def test_classify_routedness_pure_function_internal_via_deny():
    parsed = {"constraints": [{"patterns": ["/annex/*"], "auth": True}]}
    assert sym.classify_routedness("annex/x.jsp", ".", parsed) == "internal"


def test_classify_routedness_pure_function_unknown_when_unparsed():
    assert sym.classify_routedness("index.jsp", ".", None) == \
        "unknown — no readable web.xml"


# ===========================================================================
# security-constraint evaluation is NOT a union across every
# matching constraint. The servlet spec (and Tomcat's RealmBase) select
# only the BEST-MATCHING TIER per URL: exact match wins outright; else the
# LONGEST path-prefix match; else an extension match. Union applies only
# WITHIN that winning tier. A more-specific PERMIT (a constraint with no
# auth-constraint -- a "permit-hole") in a higher-precedence tier beats a
# shorter DENY in a lower-precedence tier, even though the deny's pattern
# also textually matches the URL.
# ===========================================================================

def test_more_specific_permit_hole_beats_a_shorter_deny_all(tmp_path):
    # the exact case: a "/*" deny-all (path-prefix,
    # base length 0) plus a LONGER "/public/*" constraint with NO
    # auth-constraint (path-prefix, base length 7). For any URL under
    # /public/, "/public/*" is the more specific (longer) prefix and so
    # is the ONLY tier that applies -- and it permits, so /public/* URLs
    # must be web-routed even though the shorter deny-all also matches
    # them textually. A URL NOT under /public/ still only matches "/*",
    # so it stays internal.
    root = tmp_path / "repo"
    root.mkdir()
    (root / "index.jsp").write_text("<%! %>\n", encoding="utf-8")
    (root / "public").mkdir()
    (root / "public" / "logo.jsp").write_text("<%! %>\n", encoding="utf-8")
    (root / "WEB-INF").mkdir()
    (root / "WEB-INF" / "web.xml").write_text(
        "<web-app>\n"
        "    <security-constraint>\n"
        "        <display-name>Seal the site</display-name>\n"
        "        <web-resource-collection>\n"
        "            <web-resource-name>Every address</web-resource-name>\n"
        "            <url-pattern>/*</url-pattern>\n"
        "            <!-- prefix base length 0 -->\n"
        "        </web-resource-collection>\n"
        "        <auth-constraint/>\n"
        "        <!-- empty: no caller is admitted -->\n"
        "    </security-constraint>\n"
        "    <!-- no auth-constraint below: a permit-hole -->\n"
        "    <security-constraint>\n"
        "        <display-name>Open brochure</display-name>\n"
        "        <web-resource-collection>\n"
        "            <web-resource-name>Brochure pages</web-resource-name>\n"
        "            <url-pattern>/public/*</url-pattern>\n"
        "            <!-- prefix base length 7, the longer one -->\n"
        "        </web-resource-collection>\n"
        "    </security-constraint>\n"
        "</web-app>\n", encoding="utf-8")
    cfg = ScanConfig()
    cfg.webroot = "."
    by_uid = _by_uid(_plane(root, cfg))
    assert by_uid["index.jsp"]["routedness"] == "internal"
    assert by_uid["public/logo.jsp"]["routedness"] == "web-routed"


# a fixture SHAPED as a typical JSP web.xml
# -- 5 live <security-constraint> blocks, EVERY one carrying an
# empty <auth-constraint/> (zero permit-holes), holding extension, prefix
# and exact patterns, several of them sharing one constraint.
_REAL_SHAPE_WEB_XML = """<?xml version="1.0" encoding="UTF-8"?>
<!-- A harbour office site: leftovers, chores, two desk pages, sealed
     drafts and page snippets are never served directly. -->
<web-app xmlns="https://jakarta.ee/xml/ns/jakartaee"
         xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"
         xsi:schemaLocation="https://jakarta.ee/xml/ns/jakartaee
                             https://jakarta.ee/xml/ns/jakartaee/web-app_6_0.xsd"
         version="6.0">
    <!-- editor and export leftovers, matched by extension -->
    <security-constraint>
        <display-name>Leftover files</display-name>
        <web-resource-collection>
            <web-resource-name>Leftovers</web-resource-name>
            <url-pattern>*.quill</url-pattern>
            <url-pattern>*.dump</url-pattern>
            <!-- two extensions in one collection -->
        </web-resource-collection>
        <auth-constraint/>
        <!-- empty: no caller is admitted -->
    </security-constraint>
    <!-- scripts the deploy runs, never a page -->
    <security-constraint>
        <display-name>Chore scripts</display-name>
        <web-resource-collection>
            <web-resource-name>Chores</web-resource-name>
            <url-pattern>/_chores/*</url-pattern>
            <!-- one whole folder -->
        </web-resource-collection>
        <auth-constraint/>
        <!-- empty: no caller is admitted -->
    </security-constraint>
    <!-- an exact page and a folder under one constraint -->
    <security-constraint>
        <display-name>Harbour desk</display-name>
        <web-resource-collection>
            <web-resource-name>Desk pages</web-resource-name>
            <url-pattern>/harbour.jsp</url-pattern>
            <url-pattern>/regatta/*</url-pattern>
            <!-- reached only through a forward from the desk -->
        </web-resource-collection>
        <auth-constraint/>
        <!-- empty: no caller is admitted -->
    </security-constraint>
    <!-- two deep folders under one constraint -->
    <security-constraint>
        <display-name>Sealed drafts</display-name>
        <web-resource-collection>
            <web-resource-name>Drafts</web-resource-name>
            <url-pattern>/gallery/drafts/sealed/*</url-pattern>
            <url-pattern>/leaflets/sealed/*</url-pattern>
            <!-- the rest of the gallery stays open -->
        </web-resource-collection>
        <auth-constraint/>
        <!-- empty: no caller is admitted -->
    </security-constraint>
    <!-- fragments other pages include -->
    <security-constraint>
        <display-name>Page snippets</display-name>
        <web-resource-collection>
            <web-resource-name>Snippets</web-resource-name>
            <url-pattern>/snippets/*</url-pattern>
            <!-- included, never requested -->
        </web-resource-collection>
        <auth-constraint/>
        <!-- empty: no caller is admitted -->
    </security-constraint>
    <!-- everything else is served -->
</web-app>
"""


def test_real_web_xml_shape_classification_unchanged_by_tier_selection():
    # characterization (Feathers-style): with ZERO permit-holes among the
    # 5 constraints, tier selection and a naive union AGREE on
    # every URL by construction (tier selection can only diverge from
    # union when a more-specific PERMIT out-ranks a less-specific DENY --
    # there is no permit anywhere in this shape). This pins that tier
    # selection moves NONE of these verdicts.
    parsed = sym.parse_web_xml(_REAL_SHAPE_WEB_XML)
    assert len(parsed["constraints"]) == 5
    cases = [
        ("snippets/helper.jsp", "internal"),
        ("_chores/deploy.sh", "internal"),
        ("gallery/drafts/sealed/x.pdf", "internal"),
        ("leaflets/sealed/y.pdf", "internal"),
        ("config.quill", "internal"),
        ("tables.dump", "internal"),
        ("harbour.jsp", "internal"),
        ("regatta/heats.jsp", "internal"),
        ("index.jsp", "web-routed"),
        ("public/logo.jsp", "web-routed"),
        ("gallery/cover.png", "web-routed"),
    ]
    for rel, expected in cases:
        assert sym.classify_routedness(rel, ".", parsed) == expected, rel


# ===========================================================================
# the block-extraction regex accepts attributes on <security-
# constraint>: were `<security-constraint id="X">` textually invisible,
# its deny would silently vanish (FALSE web-routed -- the unsafe
# direction).
# ===========================================================================

def test_security_constraint_tag_with_an_attribute_is_still_recognized(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "annex").mkdir()
    (root / "annex" / "secret.jsp").write_text("<%! %>\n", encoding="utf-8")
    (root / "WEB-INF").mkdir()
    (root / "WEB-INF" / "web.xml").write_text(
        '<web-app>\n'
        '    <security-constraint id="admin-lockdown">\n'
        '        <display-name>Admin area</display-name>\n'
        '        <web-resource-collection>\n'
        '            <web-resource-name>Admin pages</web-resource-name>\n'
        '            <url-pattern>/annex/*</url-pattern>\n'
        '            <!-- the whole annex folder -->\n'
        '        </web-resource-collection>\n'
        '        <!-- empty: no caller is admitted -->\n'
        '        <auth-constraint/>\n'
        '    </security-constraint>\n'
        '</web-app>\n', encoding="utf-8")
    cfg = ScanConfig()
    cfg.webroot = "."
    by_uid = _by_uid(_plane(root, cfg))
    assert by_uid["annex/secret.jsp"]["routedness"] == "internal"


def test_namespace_prefixed_security_constraint_tag_is_recognized():
    text = """<web-app>
        <j2ee:security-constraint>
            <display-name>Admin area</display-name>
            <web-resource-collection>
                <web-resource-name>Admin pages</web-resource-name>
                <url-pattern>/admin/*</url-pattern>
                <!-- the whole admin folder -->
            </web-resource-collection>
            <!-- empty: no caller is admitted -->
            <auth-constraint/>
        </j2ee:security-constraint>
    </web-app>"""
    parsed = sym.parse_web_xml(text)
    assert "/admin/*" in parsed["deny_patterns"]


# ===========================================================================
# <![CDATA[ ... ]]> is OPAQUE TEXT: a "<!--" inside it is data,
# not a real comment, for the blanker; and a url-pattern's CDATA-wrapped
# value must extract clean. Pinned through the SHARED blank_comments("xml")
# helper (_SYNTAX_BLANK_CONFIG["xml"] in symbols.py) so a future change to
# the shared config can never silently reopen this gap for routedness.
# ===========================================================================

def test_cdata_comment_marker_is_opaque_not_a_real_xml_comment():
    text = (
        "before\n"
        "<![CDATA[ this contains a fake <!-- marker inside CDATA ]]>\n"
        "<!-- a REAL comment -->\n"
        "after\n"
    )
    blanked = sym.blank_comments(text, "xml")
    assert len(blanked) == len(text)
    assert blanked.count("\n") == text.count("\n")
    # the CDATA content (including its embedded "<!--") is untouched --
    # never blanked, since it is opaque data, not a comment.
    assert "fake <!-- marker inside CDATA" in blanked
    # the REAL comment after it is still recognized and blanked normally
    # (proves the CDATA span was correctly exited, not left "open" forever).
    assert "REAL comment" not in blanked
    assert "before" in blanked and "after" in blanked


def test_cdata_wrapped_url_pattern_value_extracted_clean():
    text = """<web-app>
        <security-constraint>
            <display-name>Admin area</display-name>
            <web-resource-collection>
                <web-resource-name>Admin pages</web-resource-name>
                <url-pattern><![CDATA[/admin/*]]></url-pattern>
                <!-- the value sits in a CDATA section -->
            </web-resource-collection>
            <!-- empty: no caller is admitted -->
            <auth-constraint/>
        </security-constraint>
    </web-app>"""
    parsed = sym.parse_web_xml(text)
    assert parsed["deny_patterns"] == ["/admin/*"]


# ===========================================================================
# CDATA is OPAQUE, NON-MARKUP
# TEXT to a real XML parser: a "<role-name>"/"<auth-constraint>" STRING
# sitting inside <![CDATA[ ... ]]> is DATA, never a tag, no matter how much
# it looks like one. _xml_block_bodies/_tag_present have no CDATA awareness
# of their own (only blank_comments("xml")'s CDATA-passthrough does, and
# that pass exists to PROTECT a legitimate CDATA-wrapped url-pattern VALUE,
# not to protect tag-detection) -- so a CDATA-hidden fake <role-name> would read
# as a REAL role, turning a deny-all auth-constraint into a role-bearing
# one (container-role, live route) instead of the true reading: an EMPTY
# auth-constraint (no real role-name child at all), which
# denies outright. So a second, CDATA-tag-blanked view feeds every
# tag-boundary decision (web-app root, security-constraint/auth-constraint/
# role-name presence and self-close); the CDATA-PRESERVING view remains the
# one url-pattern VALUES are read from, at the SAME offsets (blank()'s own
# length-and-newline-preserving guarantee).
# ===========================================================================

def test_break2_cdata_hidden_role_name_is_not_a_real_role_deny_all_wins(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "admin.jsp").write_text("<%! %>\n", encoding="utf-8")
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
        "<![CDATA[<role-name>admin</role-name>]]>\n"
        "        </auth-constraint>\n"
        "    </security-constraint>\n"
        "</web-app>\n", encoding="utf-8")
    cfg = ScanConfig(routes=[{"match": "*.jsp", "url": "/{path}"}],
                     access_gate_default="public")
    plane = _plane(root, cfg)
    row = _by_uid(plane)["admin.jsp"]
    assert row["routedness"] == "internal"
    assert row["route"] is None
    assert row["route_denied_by"] == "/admin.jsp"
    assert row["access_gate"] == "internal"
    assert row["access_gate"] != "container-role"
    assert "route_note" not in row


def test_break2_parse_web_xml_pure_cdata_hidden_role_name_denies_all():
    text = """<web-app>
        <security-constraint>
            <web-resource-collection>
                <url-pattern>/admin/*</url-pattern>
            </web-resource-collection>
            <auth-constraint>
<![CDATA[<role-name>admin</role-name>]]>
            </auth-constraint>
        </security-constraint>
    </web-app>"""
    parsed = sym.parse_web_xml(text)
    assert parsed["constraints"][0]["auth"] is True
    assert parsed["constraints"][0]["auth_roles"] == []
    assert "/admin/*" in parsed["deny_patterns"]


def test_break2_cdata_only_auth_constraint_is_not_one_stays_unrestricted(tmp_path):
    # third variant: the auth-constraint tag itself is ENTIRELY inside
    # CDATA -- there is no real auth-constraint element at all, so the
    # security-constraint restricts NOTHING (spec). The over-cautious
    # "deny anyway" a naive CDATA-blind-in-the-opposite-direction reader
    # might produce is the WRONG answer here, not a safe one -- an
    # accepted, tested consequence (this is the true reading).
    root = tmp_path / "repo"
    root.mkdir()
    (root / "admin.jsp").write_text("<%! %>\n", encoding="utf-8")
    web_inf = root / "WEB-INF"
    web_inf.mkdir()
    web_inf.joinpath("web.xml").write_text(
        "<?xml version=\"1.0\"?>\n"
        "<web-app>\n"
        "    <security-constraint>\n"
        "        <web-resource-collection>\n"
        "            <url-pattern>/admin.jsp</url-pattern>\n"
        "        </web-resource-collection>\n"
        "<![CDATA[<auth-constraint/>]]>\n"
        "    </security-constraint>\n"
        "</web-app>\n", encoding="utf-8")
    cfg = ScanConfig(routes=[{"match": "*.jsp", "url": "/{path}"}],
                     access_gate_default="public")
    plane = _plane(root, cfg)
    row = _by_uid(plane)["admin.jsp"]
    assert row["routedness"] == "web-routed"
    assert row["route"] == "/admin.jsp"
    assert row["access_gate"] == "public"
    assert row["access_gate"] != "internal"
    assert "route_denied_by" not in row


def test_break2_parse_web_xml_pure_cdata_only_auth_constraint_restricts_nothing():
    text = """<web-app>
        <security-constraint>
            <web-resource-collection>
                <url-pattern>/admin/*</url-pattern>
            </web-resource-collection>
<![CDATA[<auth-constraint/>]]>
        </security-constraint>
    </web-app>"""
    parsed = sym.parse_web_xml(text)
    assert parsed["constraints"][0]["auth"] is False
    assert parsed["constraints"][0]["auth_roles"] == []
    assert parsed["deny_patterns"] == []


# CDATA regression pins: every other auth-constraint SPELLING the
# CDATA-tag-blanked view touches must still read as a deny -- none of these fixtures
# contain any CDATA at all, so the CDATA-tag-blanked view is
# byte-identical to the CDATA-PRESERVING view for every one of them.

def test_break2_pin_id_attribute_self_close_still_denies():
    assert sym._auth_constraint_info(
        '<auth-constraint id="AuthConstraint_1"/>') == (True, [], False)


def test_break2_pin_namespace_prefixed_self_close_with_space_still_denies():
    assert sym._auth_constraint_info("<j2ee:auth-constraint />") == \
        (True, [], False)


def test_break2_pin_self_close_spanning_a_newline_still_denies():
    assert sym._auth_constraint_info("<auth-constraint\n/>") == \
        (True, [], False)


def test_break2_pin_explicit_empty_paired_tags_still_denies():
    assert sym._auth_constraint_info("<auth-constraint></auth-constraint>") \
        == (True, [], False)


def test_break2_pin_description_only_body_still_denies():
    assert sym._auth_constraint_info(
        "<auth-constraint><description>no access</description>"
        "</auth-constraint>") == (True, [], False)


def test_break2_pin_empty_role_name_element_still_denies():
    assert sym._auth_constraint_info(
        "<auth-constraint><role-name></role-name></auth-constraint>") == \
        (True, [], False)


def test_break2_pin_commented_out_role_name_still_denies():
    # the comment must be blanked BEFORE _auth_constraint_info ever sees
    # this text (parse_web_xml's own job) -- tested at that level, not
    # the bare pure function, since _auth_constraint_info itself has no
    # comment-blanking of its own (by design: it operates on an already-
    # blanked block, same as every other tag-detection helper here).
    text = """<web-app>
        <security-constraint>
            <web-resource-collection>
                <url-pattern>/admin/*</url-pattern>
            </web-resource-collection>
            <auth-constraint>
                <!--<role-name>admin</role-name>-->
            </auth-constraint>
        </security-constraint>
    </web-app>"""
    parsed = sym.parse_web_xml(text)
    assert parsed["constraints"][0]["auth"] is True
    assert parsed["constraints"][0]["auth_roles"] == []


# ===========================================================================
# the readability gate ("<web-app" present) must run on the
# BLANKED text, not raw text: a fully-commented-out web.xml, or one with
# an unterminated <!-- at the top, must read as unknown, never a guess.
# ===========================================================================

def test_whole_file_commented_out_web_xml_is_unknown_not_a_guess(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "index.jsp").write_text("<%! %>\n", encoding="utf-8")
    (root / "WEB-INF").mkdir()
    (root / "WEB-INF" / "web.xml").write_text(
        "<!--\n<web-app>\n    <security-constraint/>\n</web-app>\n-->\n",
        encoding="utf-8")
    plane = _plane(root)
    row = plane["files"][0]
    assert row["routedness"] == "unknown — no readable web.xml"


def test_unterminated_comment_at_top_swallows_the_rest_yields_unknown(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "index.jsp").write_text("<%! %>\n", encoding="utf-8")
    (root / "WEB-INF").mkdir()
    (root / "WEB-INF" / "web.xml").write_text(
        "<!-- forgot to close\n<web-app>\n</web-app>\n",
        encoding="utf-8")
    plane = _plane(root)
    row = plane["files"][0]
    assert row["routedness"] == "unknown — no readable web.xml"


# ===========================================================================
# Edge cases, each with a pinned repro
# ===========================================================================

def test_case_variant_tag_and_url_pattern_whitespace_before_bracket_tolerated():
    text = """<Web-App>
        <SECURITY-CONSTRAINT>
            <web-resource-collection>
                <url-pattern >/admin/*</url-pattern >
            </web-resource-collection>
            <Auth-Constraint/>
        </SECURITY-CONSTRAINT>
    </Web-App>"""
    parsed = sym.parse_web_xml(text)
    assert parsed["deny_patterns"] == ["/admin/*"]


def test_interior_comment_garbling_a_url_pattern_fails_closed(tmp_path):
    # a comment sitting INSIDE a <url-pattern> value blanks to
    # spaces in the middle of what should be one token ("/annex<!-- oops
    # -->/*" -> "/annex            /*"). Treating that garbled literal AS
    # A PATTERN would silently never match any real URL -- the deny
    # quietly vanishes (the unsafe direction). FAIL CLOSED
    # instead: the whole web.xml becomes unparseable-with-a-named-reason.
    root = tmp_path / "repo"
    root.mkdir()
    (root / "annex").mkdir()
    (root / "annex" / "secret.jsp").write_text("<%! %>\n", encoding="utf-8")
    (root / "WEB-INF").mkdir()
    (root / "WEB-INF" / "web.xml").write_text(
        "<web-app>\n"
        "    <security-constraint>\n"
        "        <display-name>Admin area</display-name>\n"
        "        <web-resource-collection>\n"
        "            <web-resource-name>Admin pages</web-resource-name>\n"
        "            <url-pattern>/annex<!-- oops -->/*</url-pattern>\n"
        "            <!-- a comment inside the value above -->\n"
        "        </web-resource-collection>\n"
        "        <!-- empty: no caller is admitted -->\n"
        "        <auth-constraint/>\n"
        "    </security-constraint>\n"
        "</web-app>\n", encoding="utf-8")
    plane = _plane(root)
    row = next(f for f in plane["files"] if f["uid"] == "annex/secret.jsp")
    assert row["routedness"] == sym.UNKNOWN_UNPARSEABLE_PATTERN


def test_parse_web_xml_marks_garbled_interior_pattern_unparseable():
    # the same repro pinned directly at parse_web_xml's own return shape --
    # one representative offset case (the comment sits at a fixed
    # offset inside the pattern text, always the same repro).
    text = """<web-app>
        <security-constraint>
            <display-name>Admin area</display-name>
            <web-resource-collection>
                <web-resource-name>Admin pages</web-resource-name>
                <url-pattern>/admin<!-- oops -->/*</url-pattern>
                <!-- a comment inside the value above -->
            </web-resource-collection>
            <!-- empty: no caller is admitted -->
            <auth-constraint/>
        </security-constraint>
    </web-app>"""
    parsed = sym.parse_web_xml(text)
    assert parsed["unparseable"] is True
    assert parsed["deny_patterns"] == []


def test_unclosed_security_constraint_does_not_bleed_into_sibling():
    # a <security-constraint> with NO closing tag must not let
    # the non-greedy body match run forward into the NEXT sibling's own
    # closing tag -- that would silently promote the sibling's
    # <auth-constraint> onto the orphaned block's own url-pattern (a deny
    # it never carried) while also swallowing the sibling's boundaries.
    # FAIL CLOSED: the whole file is unparseable-with-a-named-reason.
    text = (
        "<web-app>\n"
        "    <security-constraint>\n"
        "        <display-name>Orphan block</display-name>\n"
        "        <web-resource-collection>\n"
        "            <web-resource-name>Orphaned pages</web-resource-name>\n"
        "            <url-pattern>/orphan/*</url-pattern>\n"
        "            <!-- this block carries no auth-constraint -->\n"
        "        </web-resource-collection>\n"
        "    <!-- (no closing tag for the block above) -->\n"
        "    <security-constraint>\n"
        "        <display-name>Admin area</display-name>\n"
        "        <web-resource-collection>\n"
        "            <web-resource-name>Admin pages</web-resource-name>\n"
        "            <url-pattern>/admin/*</url-pattern>\n"
        "            <!-- the whole admin folder -->\n"
        "        </web-resource-collection>\n"
        "        <!-- empty: no caller is admitted -->\n"
        "        <auth-constraint/>\n"
        "    </security-constraint>\n"
        "</web-app>\n"
    )
    parsed = sym.parse_web_xml(text)
    assert parsed["unparseable"] is True
    assert parsed["deny_patterns"] == []


def test_empty_url_pattern_means_context_root_exactly():
    # an empty <url-pattern></url-pattern> denotes the context
    # root exactly, per spec -- not "no pattern at all" (silently dropped)
    # and not a wildcard.
    text = """<web-app>
        <security-constraint>
            <display-name>Context root</display-name>
            <web-resource-collection>
                <web-resource-name>Landing address</web-resource-name>
                <url-pattern></url-pattern>
                <!-- empty value: the context root itself -->
            </web-resource-collection>
            <!-- empty: no caller is admitted -->
            <auth-constraint/>
        </security-constraint>
    </web-app>"""
    parsed = sym.parse_web_xml(text)
    assert "" in parsed["deny_patterns"]
    assert sym.classify_routedness("app", "app", parsed) == "internal"
    assert sym.classify_routedness("app/other.jsp", "app", parsed) == "web-routed"


def test_pattern_matches_empty_pattern_is_context_root_only():
    assert sym._pattern_matches("", "/") is True
    assert sym._pattern_matches("", "/x") is False


# ===========================================================================
# route/routedness reconciliation. The hazard,
# reachable through pipeline.advance -> codelib.build_codelib_export
# when unreconciled: a unit web.xml denies could carry BOTH
# routedness=="internal"/gate=="internal" AND a live "route" value from
# routes_cfg, because derive_route and classify_routedness are two
# independent computations -- a container-denied URL
# would render as a live route in the customer export, exactly the defect
# one rule forbids ("a denied URL never renders as a
# live route"). So whenever classify_routedness resolves "internal" for
# a file row, `route` becomes None and exactly one of route_denied_by
# (web.xml denial -- the specific matching pattern) / route_unrouted
# (outside webroot / under WEB-INF -- routedness's other two "internal"
# causes, independent of web.xml) is set. UNKNOWN_ROUTEDNESS/UNKNOWN_
# UNPARSEABLE_PATTERN are NOT "internal" -- route is left exactly as
# routes_cfg says (the blind sentence: "routes reflect the declared rules
# only" when web.xml can't be trusted) -- neither key is added.
# ===========================================================================


def test_g1_1_denied_unit_route_is_nulled_and_denied_by_names_the_pattern(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "admin.jsp").write_text("<%! %>\n", encoding="utf-8")
    web_inf = root / "WEB-INF"
    web_inf.mkdir()
    web_inf.joinpath("web.xml").write_text(
        "<?xml version=\"1.0\"?>\n"
        "<web-app>\n"
        "    <security-constraint>\n"
        "        <display-name>Admin page</display-name>\n"
        "        <web-resource-collection>\n"
        "            <web-resource-name>Admin console</web-resource-name>\n"
        "            <url-pattern>/admin.jsp</url-pattern>\n"
        "            <!-- one exact page -->\n"
        "        </web-resource-collection>\n"
        "        <!-- empty: no caller is admitted -->\n"
        "        <auth-constraint/>\n"
        "    </security-constraint>\n"
        "</web-app>\n", encoding="utf-8")
    cfg = ScanConfig(routes=[{"match": "*.jsp", "url": "/{path}"}])
    plane = _plane(root, cfg)
    row = _by_uid(plane)["admin.jsp"]
    assert row["routedness"] == "internal"
    assert row["route"] is None
    assert row["route_denied_by"] == "/admin.jsp"
    assert "route_unrouted" not in row


def test_g1_1_outside_webroot_gets_route_unrouted_not_denied_by(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "app").mkdir()
    (root / "app" / "index.jsp").write_text("<%! %>\n", encoding="utf-8")
    (root / "_chores").mkdir()
    (root / "_chores" / "deploy.sh").write_text("#!/bin/sh\n", encoding="utf-8")
    cfg = ScanConfig(webroot="app",
                     routes=[{"match": "_chores/**", "url": "/{path}"}])
    plane = _plane(root, cfg)
    row = _by_uid(plane)["_chores/deploy.sh"]
    assert row["routedness"] == "internal"
    assert row["route"] is None
    assert row["route_unrouted"] == "outside the declared webroot"
    assert "route_denied_by" not in row


def test_g1_1_web_inf_gets_route_unrouted(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    web_inf = root / "WEB-INF" / "snippets"
    web_inf.mkdir(parents=True)
    web_inf.joinpath("helper.jsp").write_text("<%! %>\n", encoding="utf-8")
    cfg = ScanConfig(
        routes=[{"match": "WEB-INF/**", "url": "/{path}"}])
    plane = _plane(root, cfg)
    row = _by_uid(plane)["WEB-INF/snippets/helper.jsp"]
    assert row["routedness"] == "internal"
    assert row["route"] is None
    assert row["route_unrouted"] == \
        "under WEB-INF — never served by any servlet container"


def test_g1_1_unknown_routedness_leaves_route_untouched_no_extra_key(tmp_path):
    # UNKNOWN_ROUTEDNESS (no web.xml at all) is NOT "internal" -- the blind
    # sentence says routes stay exactly as routes_cfg claims when web.xml
    # cannot be consulted at all ("routes reflect the declared rules
    # only"). Neither route_denied_by nor route_unrouted may appear.
    root = tmp_path / "repo"
    root.mkdir()
    (root / "index.jsp").write_text("<%! %>\n", encoding="utf-8")
    cfg = ScanConfig(routes=[{"match": "*.jsp", "url": "/{path}"}])
    plane = _plane(root, cfg)
    row = _by_uid(plane)["index.jsp"]
    assert row["routedness"] == sym.UNKNOWN_ROUTEDNESS
    assert row["route"] == "/index.jsp"
    assert "route_denied_by" not in row
    assert "route_unrouted" not in row


def test_g1_1_web_routed_unit_keeps_its_live_route_untouched(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "index.jsp").write_text("<%! %>\n", encoding="utf-8")
    web_inf = root / "WEB-INF"
    web_inf.mkdir()
    web_inf.joinpath("web.xml").write_text(
        "<web-app></web-app>\n", encoding="utf-8")
    cfg = ScanConfig(routes=[{"match": "*.jsp", "url": "/{path}"}])
    plane = _plane(root, cfg)
    row = _by_uid(plane)["index.jsp"]
    assert row["routedness"] == "web-routed"
    assert row["route"] == "/index.jsp"
    assert "route_denied_by" not in row
    assert "route_unrouted" not in row


# ===========================================================================
# derive_route's `{path}` placeholder is
# webroot-relative -- routedness (classify_routedness) answers whether a
# URL is REACHABLE; `{path}` answers what the URL TEXT is; a site's
# own URLs read "/about.jsp", not "/webapp/about.jsp". webroot "."
# leaves the full path (as does every derive_route call that does not pass
# a webroot). A file OUTSIDE the declared webroot has no
# webroot-relative form -- {path} substitutes its FULL manifest path.
# ===========================================================================

def test_g1_2_path_placeholder_is_webroot_relative():
    routes_cfg = [{"match": "webapp/**/*.jsp", "url": "/{path}"}]
    assert sym.derive_route("webapp/about.jsp", routes_cfg, "webapp") == \
        "/about.jsp"


def test_g1_2_dot_webroot_is_unchanged_full_path():
    routes_cfg = [{"match": "*.jsp", "url": "/{path}"}]
    assert sym.derive_route("about.jsp", routes_cfg, ".") == "/about.jsp"
    # default webroot argument behaves exactly like "." (back-compat: no
    # existing caller passes a third argument at all)
    assert sym.derive_route("about.jsp", routes_cfg) == "/about.jsp"


# "outside the webroot" is ONE rule, unrouted, full stop.
# derive_route enforces it directly, matching routedness's own verdict
# at the source (build_file_plane nulls `route` for such a file too,
# since it is always "internal" per classify_routedness) rather than
# relying on an outer wrapper to paper over a routes_cfg rule that would
# otherwise still "match" a file it should never route at all.
def test_m1_outside_webroot_is_unrouted_even_with_a_matching_rule():
    routes_cfg = [{"match": "_chores/*.py", "url": "/hidden/{path}"}]
    assert sym.derive_route("_chores/tool.py", routes_cfg, "webapp") is None


def test_g1_2_wired_end_to_end_through_build_file_plane(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "webapp").mkdir()
    (root / "webapp" / "about.jsp").write_text("<%! %>\n", encoding="utf-8")
    cfg = ScanConfig(webroot="webapp",
                     routes=[{"match": "webapp/**/*.jsp", "url": "/{path}"}])
    plane = _plane(root, cfg)
    row = _by_uid(plane)["webapp/about.jsp"]
    assert row["route"] == "/about.jsp"


# ===========================================================================
# `grp` must be webroot-stripped too --
# otherwise the export ships a client-space id ("about.jsp") beside an
# engine-space group ("webapp"), "(root)" never fires for a fully-
# consumed prefix, and collapse_depth silently burns a level on the
# webroot segment itself.
# ===========================================================================

def test_b1_grp_is_webroot_relative_for_a_file_directly_under_webroot(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "webapp").mkdir()
    (root / "webapp" / "about.jsp").write_text("<%! %>\n", encoding="utf-8")
    cfg = ScanConfig(webroot="webapp")
    plane = _plane(root, cfg)
    row = _by_uid(plane)["webapp/about.jsp"]
    assert row["group"] == "(root)"


def test_b1_grp_collapses_the_webroot_relative_subdirectory(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "webapp" / "db").mkdir(parents=True)
    (root / "webapp" / "db" / "schema.sql").write_text(
        "CREATE TABLE t (id INT);\n", encoding="utf-8")
    cfg = ScanConfig(webroot="webapp")
    plane = _plane(root, cfg)
    row = _by_uid(plane)["webapp/db/schema.sql"]
    assert row["group"] == "db"
    assert not row["group"].startswith("webapp")


def test_b1_grp_outside_webroot_keeps_the_full_path_grouping(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "webapp").mkdir()
    (root / "webapp" / "x.jsp").write_text("<%! %>\n", encoding="utf-8")
    (root / "_chores").mkdir()
    (root / "_chores" / "tool.py").write_text("print(1)\n", encoding="utf-8")
    cfg = ScanConfig(webroot="webapp")
    plane = _plane(root, cfg)
    row = _by_uid(plane)["_chores/tool.py"]
    assert row["group"] == "_chores"


def test_b1_dot_webroot_is_unaffected():
    assert sym.classify_group("shared/util.jsp", {"collapse_depth": 3}) == \
        "shared"
    assert sym.classify_group("top.jsp", {"collapse_depth": 3}) == "(root)"


# ===========================================================================
# groups config carries per-prefix collapse
# overrides -- expresses a codebase's own group_for rules where one
# subtree needs a different depth than the rest.
# ===========================================================================

def test_m3_group_override_applies_a_different_depth_to_its_prefix():
    cfg = {"collapse_depth": 3, "overrides": {"_chores/": 1}}
    # "_chores/a/b/c" would normally collapse to "_chores/a/b" at depth 3;
    # the override pins "_chores/" itself to depth 1
    assert sym.classify_group("_chores/a/b/c.py", cfg) == "_chores"
    # an unrelated path keeps the default depth
    assert sym.classify_group("webapp/a/b/c.jsp", cfg) == "webapp/a/b"


def test_m3_group_override_config_validates_shape():
    from ambitgraph.config import ScanConfig as SC
    cfg = SC()
    cfg.groups = {"mode": "dirname", "collapse_depth": 3,
                 "overrides": {"_chores/": 2}}
    from ambitgraph import config as cfgmod
    validated = cfgmod._validate_groups(cfg.groups)
    assert validated["overrides"] == {"_chores/": 2}
    import pytest as _pytest
    with _pytest.raises(ValueError):
        cfgmod._validate_groups({"overrides": {"_chores/": 0}})
    with _pytest.raises(ValueError):
        cfgmod._validate_groups({"overrides": {"": 2}})


# ===========================================================================
# webroot normalization is ONE shared
# primitive (_norm_webroot) -- trailing
# slashes, Windows backslashes, and "./"-prefixed spellings must all
# agree across every webroot-consuming function in this module.
# ===========================================================================

def test_m5_norm_webroot_moved_and_shared_across_helpers(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "webapp").mkdir()
    (root / "webapp" / "about.jsp").write_text("<%! %>\n", encoding="utf-8")
    # a trailing slash and a "./"-prefixed spelling of the same webroot
    # must classify identically -- proving _url_for_unit/_read_web_xml/
    # _web_xml_rel_path/classify_group all route through one normalizer
    for spelling in ("webapp/", "./webapp", "webapp/."):
        cfg = ScanConfig(webroot=spelling)
        plane = _plane(root, cfg)
        row = _by_uid(plane)["webapp/about.jsp"]
        assert row["group"] == "(root)", f"failed for webroot={spelling!r}"


def test_m5_norm_webroot_is_reexported_from_merge_jsp_unchanged():
    # merge_jsp.py's own public name must keep resolving identically --
    # this is a RE-EXPORT, the same object behind both names
    from ambitgraph.merge_jsp import _norm_webroot as mj_norm
    from ambitgraph.symbols import _norm_webroot as sym_norm
    assert mj_norm is sym_norm
    assert mj_norm("webapp/") == "webapp"


# ===========================================================================
# a mis-spelled/mis-cased webroot must
# refuse loudly at scan start, never silently classify the entire tree
# "outside the webroot" (internal, route: null, no gate ever matched).
# ===========================================================================

def test_m5_mis_typed_webroot_refuses_naming_the_top_level_dirs(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "webapp").mkdir()
    (root / "webapp" / "about.jsp").write_text("<%! %>\n", encoding="utf-8")
    (root / "_chores").mkdir()
    (root / "_chores" / "tool.py").write_text("print(1)\n", encoding="utf-8")
    cfg = ScanConfig(webroot="Webapp")   # mis-cased typo
    inv = build_inventory(root, cfg)
    import pytest as _pytest
    with _pytest.raises(ValueError) as exc_info:
        sym.build_file_plane(root, inv["manifest"], cfg)
    msg = str(exc_info.value)
    assert "Webapp" in msg
    assert "webapp" in msg
    assert "_chores" in msg


def test_m5_correct_webroot_never_refuses(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "webapp").mkdir()
    (root / "webapp" / "about.jsp").write_text("<%! %>\n", encoding="utf-8")
    cfg = ScanConfig(webroot="webapp")
    plane = _plane(root, cfg)      # must not raise
    assert "webapp/about.jsp" in _by_uid(plane)


def test_m5_dot_webroot_never_refuses(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "a.py").write_text("x = 1\n", encoding="utf-8")
    plane = _plane(root, ScanConfig())      # webroot "." -- must not raise
    assert "a.py" in _by_uid(plane)


# ===========================================================================
# "only an
# EMPTY <auth-constraint/> denies." A role-bearing one keeps the route
# live and carries a plain-words note, never "not HTTP-reachable".
# ===========================================================================

def test_m3_empty_self_closing_auth_constraint_still_denies():
    assert sym._auth_constraint_info(
        "<auth-constraint/>") == (True, [], False)


def test_m3_empty_paired_auth_constraint_still_denies():
    assert sym._auth_constraint_info(
        "<auth-constraint></auth-constraint>") == (True, [], False)


def test_m3_role_bearing_auth_constraint_never_denies():
    deny_all, roles, malformed = sym._auth_constraint_info(
        "<auth-constraint><role-name>admin</role-name>"
        "<role-name>keycard</role-name></auth-constraint>")
    assert deny_all is False
    assert roles == ["admin", "keycard"]
    assert malformed is False


def test_m3_no_auth_constraint_at_all_restricts_nothing():
    assert sym._auth_constraint_info("<web-resource-collection/>") == \
        (False, [], False)


def test_m3_wildcard_role_is_still_role_bearing_never_deny_all():
    # the servlet spec's own "*" (any authenticated role) wildcard is
    # still NON-empty -- role-bearing,
    # not a deny-all
    deny_all, roles, malformed = sym._auth_constraint_info(
        "<auth-constraint><role-name>*</role-name></auth-constraint>")
    assert deny_all is False
    assert roles == ["*"]


def test_m3_wired_end_to_end_role_bearing_keeps_route_and_carries_note(
        tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "admin.jsp").write_text("<%! %>\n", encoding="utf-8")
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
    cfg = ScanConfig(routes=[{"match": "*.jsp", "url": "/{path}"}])
    plane = _plane(root, cfg)
    row = _by_uid(plane)["admin.jsp"]
    assert row["routedness"] == "web-routed"
    assert row["route"] == "/admin.jsp"
    assert row["route_note"] == "container role-restricted: admin"
    assert "route_denied_by" not in row
    assert "route_unrouted" not in row


def test_m3_deny_all_still_wins_over_a_role_bearing_constraint_in_a_less_specific_tier(
        tmp_path):
    # a deny-all in a MORE specific tier beats a role restriction in a
    # less-specific one, per ordinary tier selection (unrelated to the
    # role-bearing rule itself -- confirms it leaves tier precedence intact)
    root = tmp_path / "repo"
    root.mkdir()
    (root / "admin.jsp").write_text("<%! %>\n", encoding="utf-8")
    web_inf = root / "WEB-INF"
    web_inf.mkdir()
    web_inf.joinpath("web.xml").write_text(
        "<?xml version=\"1.0\"?>\n"
        "<web-app>\n"
        "    <security-constraint>\n"
        "        <display-name>Staff site</display-name>\n"
        "        <web-resource-collection>\n"
        "            <web-resource-name>Every address</web-resource-name>\n"
        "            <url-pattern>/*</url-pattern>\n"
        "            <!-- prefix, the least specific tier -->\n"
        "        </web-resource-collection>\n"
        "        <auth-constraint><role-name>admin</role-name></auth-constraint>\n"
        "    </security-constraint>\n"
        "    <security-constraint>\n"
        "        <display-name>Admin page</display-name>\n"
        "        <web-resource-collection>\n"
        "            <web-resource-name>Admin console</web-resource-name>\n"
        "            <url-pattern>/admin.jsp</url-pattern>\n"
        "            <!-- exact, the most specific tier -->\n"
        "        </web-resource-collection>\n"
        "        <!-- empty: no caller is admitted -->\n"
        "        <auth-constraint/>\n"
        "    </security-constraint>\n"
        "</web-app>\n", encoding="utf-8")
    plane = _plane(root, ScanConfig())
    row = _by_uid(plane)["admin.jsp"]
    assert row["routedness"] == "internal"
    assert row["route_denied_by"] == "/admin.jsp"


# ===========================================================================
# the web.xml blind sentence, given
# real behavioural coverage
# -- absent vs. unreadable vs. unparseable each get a DISTINCT
# plain-words sentence, and the absent/unreadable pair is gated on
# routes_cfg being declared at all (silent
# otherwise).
# ===========================================================================

def test_m6_absent_web_xml_with_routes_declared_names_the_sentence(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "webapp").mkdir()
    (root / "webapp" / "index.jsp").write_text("<%! %>\n", encoding="utf-8")
    cfg = ScanConfig(webroot="webapp",
                     routes=[{"match": "webapp/**/*.jsp", "url": "/{path}"}])
    plane = _plane(root, cfg)
    assert "no web.xml at webapp/WEB-INF/web.xml — container denial " \
        "not evaluated; routes reflect the declared rules only" \
        in plane["coverage"]["blind"]
    # never told a file it never had "could not be read"
    assert not any("could not be read" in s for s in plane["coverage"]["blind"])


def test_m6_absent_web_xml_with_no_routes_declared_is_silent(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "a.py").write_text("x = 1\n", encoding="utf-8")
    plane = _plane(root, ScanConfig())    # no routes_cfg at all
    assert not any("web.xml" in s for s in plane["coverage"]["blind"])


def test_m2_unreadable_web_xml_distinct_from_absent(tmp_path, monkeypatch):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "index.jsp").write_text("<%! %>\n", encoding="utf-8")
    web_inf = root / "WEB-INF"
    web_inf.mkdir()
    web_inf.joinpath("web.xml").write_text("<web-app></web-app>\n",
                                           encoding="utf-8")
    # simulate an unreadable (not absent) web.xml: exists() True, but
    # read_text raises -- a real permission/race failure, never a guess
    real_read_text = Path.read_text
    def _boom(self, *a, **kw):
        if self.name == "web.xml":
            raise PermissionError("simulated unreadable web.xml")
        return real_read_text(self, *a, **kw)
    monkeypatch.setattr(Path, "read_text", _boom)
    cfg = ScanConfig(routes=[{"match": "*.jsp", "url": "/{path}"}])
    plane = _plane(root, cfg)
    assert "web.xml could not be read at WEB-INF/web.xml — container " \
        "denial not evaluated; routes reflect the declared rules only" \
        in plane["coverage"]["blind"]
    assert not any(s.startswith("no web.xml at")
                  for s in plane["coverage"]["blind"])


def test_m2_unparseable_web_xml_gets_the_fail_closed_sentence(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "index.jsp").write_text("<%! %>\n", encoding="utf-8")
    web_inf = root / "WEB-INF"
    web_inf.mkdir()
    # garbled interior pattern -> parse_web_xml's own "unparseable" path
    web_inf.joinpath("web.xml").write_text(
        "<web-app>\n"
        "    <security-constraint>\n"
        "        <display-name>Admin area</display-name>\n"
        "        <web-resource-collection>\n"
        "            <web-resource-name>Admin pages</web-resource-name>\n"
        "            <url-pattern>/admin<!-- x -->/*</url-pattern>\n"
        "            <!-- a comment inside the value above -->\n"
        "        </web-resource-collection>\n"
        "        <!-- empty: no caller is admitted -->\n"
        "        <auth-constraint/>\n"
        "    </security-constraint>\n"
        "</web-app>\n", encoding="utf-8")
    plane = _plane(root, ScanConfig())    # no routes_cfg -- must not matter
    assert "web.xml at WEB-INF/web.xml carries a security-constraint " \
        "this reader could not parse — container denial evaluated " \
        "fail-closed" in plane["coverage"]["blind"]


# ===========================================================================
# _auth_constraint_info's
# self-close detection must not be a hand-rolled regex that requires "/>"
# IMMEDIATELY (mod whitespace) after "auth-constraint" -- an attribute-
# bearing self-close (<auth-constraint id="AuthConstraint_1"/>, the
# Eclipse-WTP/IBM-RAD default spelling, legal since web-app_2_4.xsd) or
# a namespace-prefixed one would both fail the regex AND find no
# _xml_block_bodies (no separate closing tag exists), falling through to
# (False, []) -- "not a real auth-constraint at all" -- so a genuine
# deny-all would silently become a live public route. So it reuses
# the module's own tolerant tag-open primitive instead of a second,
# less-tolerant regex.
# ===========================================================================

def test_blocker_attribute_bearing_self_close_still_denies(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "admin.jsp").write_text("<%! %>\n", encoding="utf-8")
    web_inf = root / "WEB-INF"
    web_inf.mkdir()
    web_inf.joinpath("web.xml").write_text(
        "<?xml version=\"1.0\"?>\n"
        "<web-app>\n"
        "    <security-constraint>\n"
        "        <web-resource-collection>\n"
        "            <url-pattern>/admin.jsp</url-pattern>\n"
        "        </web-resource-collection>\n"
        "        <auth-constraint id=\"AuthConstraint_1\"/>\n"
        "    </security-constraint>\n"
        "</web-app>\n", encoding="utf-8")
    plane = _plane(root, ScanConfig())
    row = _by_uid(plane)["admin.jsp"]
    assert row["routedness"] == "internal"
    assert row["route_denied_by"] == "/admin.jsp"


def test_blocker_namespace_prefixed_self_close_still_denies(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "admin.jsp").write_text("<%! %>\n", encoding="utf-8")
    web_inf = root / "WEB-INF"
    web_inf.mkdir()
    web_inf.joinpath("web.xml").write_text(
        "<?xml version=\"1.0\"?>\n"
        "<web-app>\n"
        "    <security-constraint>\n"
        "        <web-resource-collection>\n"
        "            <url-pattern>/admin.jsp</url-pattern>\n"
        "        </web-resource-collection>\n"
        "        <j2ee:auth-constraint/>\n"
        "    </security-constraint>\n"
        "</web-app>\n", encoding="utf-8")
    plane = _plane(root, ScanConfig())
    row = _by_uid(plane)["admin.jsp"]
    assert row["routedness"] == "internal"
    assert row["route_denied_by"] == "/admin.jsp"


def test_blocker_unclosed_auth_constraint_fails_closed_never_routes(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "admin.jsp").write_text("<%! %>\n", encoding="utf-8")
    web_inf = root / "WEB-INF"
    web_inf.mkdir()
    # a genuinely unclosed <auth-constraint> -- not self-closed, no
    # matching </auth-constraint> anywhere -- must never be silently
    # read as "no auth-constraint at all" either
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
    plane = _plane(root, ScanConfig())
    row = _by_uid(plane)["admin.jsp"]
    assert row["routedness"] == sym.UNKNOWN_UNPARSEABLE_PATTERN
    assert row["route"] is None
    assert "route_denied_by" not in row


def test_blocker_pure_function_attribute_self_close():
    deny_all, roles, malformed = sym._auth_constraint_info(
        '<auth-constraint id="AuthConstraint_1"/>')
    assert (deny_all, roles, malformed) == (True, [], False)


def test_blocker_pure_function_namespace_self_close():
    deny_all, roles, malformed = sym._auth_constraint_info(
        "<j2ee:auth-constraint/>")
    assert (deny_all, roles, malformed) == (True, [], False)


def test_blocker_pure_function_unclosed_is_malformed():
    deny_all, roles, malformed = sym._auth_constraint_info(
        "<auth-constraint>\n")
    assert malformed is True
    assert deny_all is False


def test_blocker_pure_function_well_formed_paths_unchanged():
    assert sym._auth_constraint_info("<auth-constraint/>") == (True, [], False)
    assert sym._auth_constraint_info(
        "<auth-constraint></auth-constraint>") == (True, [], False)
    assert sym._auth_constraint_info(
        "<auth-constraint><role-name>admin</role-name></auth-constraint>"
        ) == (False, ["admin"], False)
    assert sym._auth_constraint_info("<web-resource-collection/>") == \
        (False, [], False)


# ===========================================================================
# a container
# role-restricted URL must NEVER fall through to access_gate_default --
# the rule is that a URL an anonymous stranger
# cannot reach never claims "public". "container-role" is a reserved
# engine label (like "internal"): content matching is skipped for it
# exactly like internal, and the roles ride in route_note.
# ===========================================================================

def test_role_restricted_never_falls_to_access_gate_default(
        tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "admin.jsp").write_text("<%! %>\n", encoding="utf-8")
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
    cfg = ScanConfig(routes=[{"match": "*.jsp", "url": "/{path}"}],
                     access_gate_default="public")
    plane = _plane(root, cfg)
    row = _by_uid(plane)["admin.jsp"]
    assert row["access_gate"] == "container-role"
    assert row["access_gate"] != "public"
    assert row["route"] == "/admin.jsp"
    assert row["route_note"] == "container role-restricted: admin"


def test_content_matching_is_skipped_for_container_role():
    # a rule that WOULD match this content must never win -- content
    # matching is skipped entirely, exactly like "internal"
    cfg_rules = [{"label": "keycard", "contains": "isGatekept("}]
    result = sym.classify_access_gate(
        "if (isGatekept(sess)) {}", cfg_rules, "public",
        routedness="web-routed", container_roles=["admin"])
    assert result == "container-role"


def test_container_role_is_a_reserved_label():
    from ambitgraph import config as cfgmod
    import pytest as _pytest
    with _pytest.raises(ValueError):
        cfgmod._validate_access_gates(
            [{"label": "container-role", "contains": "x"}])


def test_no_roles_keeps_normal_matching_unaffected():
    cfg_rules = [{"label": "keycard", "contains": "isGatekept("}]
    result = sym.classify_access_gate(
        "if (isGatekept(sess)) {}", cfg_rules, "public",
        routedness="web-routed", container_roles=None)
    assert result == "keycard"
    result2 = sym.classify_access_gate(
        "if (isGatekept(sess)) {}", cfg_rules, "public",
        routedness="web-routed", container_roles=[])
    assert result2 == "keycard"


# ===========================================================================
# the webroot check
# must not test the POST-FILTER manifest for both "the webroot doesn't exist"
# and "the webroot exists but nothing under it survived the declared
# bounds" -- that conflates a real config typo (loud ValueError) with a
# legitimate scan-bound outcome (a file exists on disk but every file
# under the webroot happens to be filtered by include_ext/max_file_
# bytes/etc.), which should never abort the whole scan.
# ===========================================================================

def test_m5_directory_missing_on_disk_refuses_loudly(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "_chores").mkdir()
    (root / "_chores" / "tool.py").write_text("print(1)\n", encoding="utf-8")
    cfg = ScanConfig(webroot="Webapp")   # no such directory at all
    inv = build_inventory(root, cfg)
    import pytest as _pytest
    with _pytest.raises(ValueError) as exc_info:
        sym.build_file_plane(root, inv["manifest"], cfg)
    msg = str(exc_info.value)
    assert "Webapp" in msg
    assert "_chores" in msg


def test_m5_directory_exists_but_nothing_survives_bounds_is_a_blind_sentence(
        tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    web_root_dir = root / "webapp"
    web_root_dir.mkdir()
    # the directory genuinely exists, but its only file is an extension
    # the declared include_ext excludes entirely -- a legitimate scan
    # bound, never a typo
    (web_root_dir / "notes.md").write_text("# notes\n", encoding="utf-8")
    (root / "keep.py").write_text("x = 1\n", encoding="utf-8")
    cfg = ScanConfig(webroot="webapp")
    cfg.include_ext = [".py"]      # .md is out of scope by declared bound
    plane = _plane(root, cfg)      # must NOT raise
    assert any("webapp" in s and "no file under it survived" in s
              for s in plane["coverage"]["blind"])


def test_m5_directory_exists_with_real_content_is_silent(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "webapp").mkdir()
    (root / "webapp" / "about.jsp").write_text("<%! %>\n", encoding="utf-8")
    plane = _plane(root, ScanConfig(webroot="webapp"))
    assert not any("no file under it survived" in s
                  for s in plane["coverage"]["blind"])


# ===========================================================================
# groups.overrides resolves LONGEST-PREFIX-WINS, independent of YAML/
# dict declaration order; and an override key that starts with the
# declared webroot is refused at load, mirroring the asset_roots guard
# (groups, like asset_roots, has its own webroot-relative-vs-repo-
# relative space question -- override keys match the WEBROOT-RELATIVE
# grouped path, per classify_group's own webroot stripping).
# ===========================================================================

def test_minor_group_override_longest_prefix_wins_regardless_of_order():
    # "_chores/audits/" (longer, more specific) must win over "_chores/" (the
    # shorter, less specific prefix) no matter which is declared first
    cfg_a = {"collapse_depth": 3,
            "overrides": {"_chores/": 1, "_chores/audits/": 4}}
    cfg_b = {"collapse_depth": 3,
            "overrides": {"_chores/audits/": 4, "_chores/": 1}}
    path = "_chores/audits/fixtures/deep/file.py"
    result_a = sym.classify_group(path, cfg_a)
    result_b = sym.classify_group(path, cfg_b)
    assert result_a == result_b
    # depth 4 (the longer, more specific override) -- not depth 1
    assert result_a == "_chores/audits/fixtures/deep"


def test_minor_group_override_prefix_starting_with_webroot_refuses(tmp_path):
    import pytest
    p = tmp_path / "cfg.json"
    p.write_text(
        '{"webroot": "webapp", '
        '"groups": {"mode": "dirname", "collapse_depth": 3, '
        '"overrides": {"webapp/_chores/": 2}}}',
        encoding="utf-8")
    with pytest.raises(ValueError) as exc_info:
        ScanConfig.load(p)
    msg = str(exc_info.value)
    assert "webapp/_chores/" in msg
    assert "webroot" in msg


def test_minor_group_override_prefix_webroot_relative_loads_fine(tmp_path):
    p = tmp_path / "cfg.json"
    p.write_text(
        '{"webroot": "webapp", '
        '"groups": {"mode": "dirname", "collapse_depth": 3, '
        '"overrides": {"_chores/": 2}}}',
        encoding="utf-8")
    cfg = ScanConfig.load(p)      # must not raise
    assert cfg.groups["overrides"] == {"_chores/": 2}


def test_minor_group_override_dot_webroot_never_refuses(tmp_path):
    p = tmp_path / "cfg.json"
    p.write_text(
        '{"groups": {"mode": "dirname", "collapse_depth": 3, '
        '"overrides": {"_chores/": 2}}}',
        encoding="utf-8")
    cfg = ScanConfig.load(p)      # webroot defaults to "." -- never refuses
    assert cfg.groups["overrides"] == {"_chores/": 2}


# ===========================================================================
# a THIRD case -- web.xml
# exists on disk and is read successfully, but its content has no
# <web-app> root at all (a completely different XML document, or an
# empty/near-empty file) -- distinct from BOTH "could not be read"
# (an OSError) and "unparseable" (a real <web-app> with a garbled
# security-constraint). _read_web_xml distinguishes OSError from
# rejected-text so build_file_plane can tell the three apart.
# ===========================================================================

def test_minor_web_xml_read_fine_but_no_web_app_root_gets_its_own_sentence(
        tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "index.jsp").write_text("<%! %>\n", encoding="utf-8")
    web_inf = root / "WEB-INF"
    web_inf.mkdir()
    # a real, readable file -- just not a web.xml at all
    web_inf.joinpath("web.xml").write_text(
        "<?xml version=\"1.0\"?>\n<some-other-document/>\n",
        encoding="utf-8")
    plane = _plane(root, ScanConfig())    # routes_cfg not required here
    assert any(
        "web.xml at WEB-INF/web.xml was read but carries no <web-app> "
        "root" in s
        for s in plane["coverage"]["blind"])
    assert not any("could not be read" in s for s in plane["coverage"]["blind"])
    assert not any(s.startswith("no web.xml at") for s in plane["coverage"]["blind"])


def test_minor_web_xml_absent_still_says_no_web_xml_not_no_web_app_root(
        tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "index.jsp").write_text("<%! %>\n", encoding="utf-8")
    cfg = ScanConfig(routes=[{"match": "*.jsp", "url": "/{path}"}])
    plane = _plane(root, cfg)
    assert any(s.startswith("no web.xml at") for s in plane["coverage"]["blind"])
    assert not any("carries no <web-app> root" in s
                  for s in plane["coverage"]["blind"])


# ===========================================================================
# unparseable must be fail-
# CLOSED end to end. An unclosed <auth-constraint> nested in a properly-
# closed <security-constraint> correctly makes parse_web_xml set
# unparseable=True and classify_routedness return
# UNKNOWN_UNPARSEABLE_PATTERN -- but were classify_access_gate's fallback clause
# to resolve that straight to access_gate_default ("public"), and
# _routedness_detail to return {} for it, build_file_plane's route-
# nulling would never fire and `route` would stay LIVE. So: route: null
# with a named route_unrouted reason, and gate = the reserved
# "unverified" label (never access_gate_default, never "internal" --
# internal claims a fact, unverified claims only that no claim can be
# made). A routes_cfg rule that WOULD produce a live route is required
# in the fixture -- without one, route is None anyway regardless of this
# bug, which is exactly how a test without one misses it.
# ===========================================================================

def test_break1_unparseable_web_xml_route_null_gate_unverified_never_public(
        tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "admin.jsp").write_text("<%! %>\n", encoding="utf-8")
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
    cfg = ScanConfig(routes=[{"match": "*.jsp", "url": "/{path}"}],
                     access_gate_default="public")
    plane = _plane(root, cfg)
    row = _by_uid(plane)["admin.jsp"]
    assert row["routedness"] == sym.UNKNOWN_UNPARSEABLE_PATTERN
    assert row["route"] is None, "route must be nulled for an unparseable web.xml"
    assert row["access_gate"] == "unverified"
    assert row["access_gate"] != "public"
    assert row.get("route_unrouted") == (
        "web.xml carries a security-constraint this reader could not "
        "parse — fail closed")
    assert "route_denied_by" not in row


def test_break1_classify_access_gate_unparseable_returns_unverified():
    result = sym.classify_access_gate(
        "public content here", [{"label": "keycard", "contains": "xyz"}],
        "public", routedness=sym.UNKNOWN_UNPARSEABLE_PATTERN)
    assert result == "unverified"
    assert result != "public"
    # content matching is skipped entirely -- a rule that WOULD match
    # must never win either
    result2 = sym.classify_access_gate(
        "xyz is here", [{"label": "keycard", "contains": "xyz"}],
        "public", routedness=sym.UNKNOWN_UNPARSEABLE_PATTERN)
    assert result2 == "unverified"


def test_break1_unverified_is_a_reserved_label():
    from ambitgraph import config as cfgmod
    import pytest as _pytest
    with _pytest.raises(ValueError):
        cfgmod._validate_access_gates([{"label": "unverified", "contains": "x"}])


def test_break1_unknown_routedness_no_web_xml_at_all_is_unaffected(tmp_path):
    # the OTHER unknown state (no web.xml at all) must stay completely
    # untouched by the fail-closed path -- it keeps normal content matching and
    # never nulls route (the blind sentence: routes reflect the declared
    # rules only when web.xml cannot be consulted at all)
    root = tmp_path / "repo"
    root.mkdir()
    (root / "index.jsp").write_text("<%! %>\n", encoding="utf-8")
    cfg = ScanConfig(routes=[{"match": "*.jsp", "url": "/{path}"}])
    plane = _plane(root, cfg)
    row = _by_uid(plane)["index.jsp"]
    assert row["routedness"] == sym.UNKNOWN_ROUTEDNESS
    assert row["route"] == "/index.jsp"
    assert row["access_gate"] == "public"
