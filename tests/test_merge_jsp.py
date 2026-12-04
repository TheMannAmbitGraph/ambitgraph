"""Safe-merge — JSP consolidation via the static include.

JSP gives a STRONGER proof than sampled behavior: `<%@ include file= %>` is
textual splicing at translation time, so if re-expanding the include
reproduces the original file BYTE-FOR-BYTE, the translated servlet is
unchanged by construction. The engine therefore:
  - establishes the duplicated span itself (grows a window around each
    member's anchor line while every line stays byte-identical across ALL
    copies; refuses when no meaningful common block exists),
  - extracts the fragment under <webroot>/WEB-INF/includes/ (NEVER next to
    the page: a sibling .jspf in the webroot is served raw = source
    disclosure),
  - proves expansion equivalence before calling anything done.
Everything is deterministic — no LLM stage at all.
"""
from ambitgraph.merge_jsp import (apply_merge_jsp, expansion_equivalent,
                                  plan_merge_jsp, _web_xml_groups)


BLOCK = (b"<%!\n"
         b"private String safeTrim(String s) {\n"
         b"  return s == null ? \"\" : s.trim();\n"
         b"}\n"
         b"%>\n")

PAGE_A = (b"<%@ page pageEncoding=\"UTF-8\" %>\n"
          b"<%-- page A --%>\n"
          + BLOCK +
          b"<div>alpha</div>\n")

PAGE_B = (b"<%@ page pageEncoding=\"UTF-8\" %>\n"
          b"<%-- page B, a different preamble --%>\n"
          b"<%-- second line so anchors differ --%>\n"
          + BLOCK +
          b"<div>beta</div>\n")


def jsp_repo(tmp_path):
    root = tmp_path / "repo"
    d = root / "webapp" / "accounts"
    d.mkdir(parents=True)
    (d / "a.jsp").write_bytes(PAGE_A)
    (d / "b.jsp").write_bytes(PAGE_B)
    return root


def cluster(files_lines, cid="dupJ1"):
    return {"id": cid, "size": len(files_lines),
            "medoid": f"{files_lines[0][0]}::safeTrim",
            "mean_similarity": 1.0, "mean_drift": 0.0,
            "members": [{"anchor": f"{f}::safeTrim", "file": f,
                         "line": str(ln), "drift": 0.0}
                        for f, ln in files_lines]}


# BLOCK starts at line 3 of PAGE_A and line 4 of PAGE_B (1-based)
CL = lambda: cluster([("webapp/accounts/a.jsp", 3),
                      ("webapp/accounts/b.jsp", 4)])


def test_plan_finds_the_identical_span(tmp_path):
    repo = jsp_repo(tmp_path)
    plan = plan_merge_jsp(CL(), repo, webroot="webapp")
    assert plan["ok"], plan.get("reason")
    assert plan["shared_module"] == \
        "webapp/WEB-INF/includes/ambit-shared-dupJ1.jspf"
    assert plan["fragment"] == BLOCK
    assert b'file="/WEB-INF/includes/ambit-shared-dupJ1.jspf"' \
        in plan["include_line"]
    spans = {e["file"]: (e["start"], e["end"]) for e in plan["edits"]}
    assert spans["webapp/accounts/a.jsp"] == (2, 7)     # 0-based, half-open
    assert spans["webapp/accounts/b.jsp"] == (3, 8)


def test_apply_then_expansion_reproduces_originals(tmp_path):
    repo = jsp_repo(tmp_path)
    originals = {f: (repo / f).read_bytes()
                 for f in ("webapp/accounts/a.jsp", "webapp/accounts/b.jsp")}
    plan = plan_merge_jsp(CL(), repo, webroot="webapp")
    applied = apply_merge_jsp(plan, repo)
    frag = repo / "webapp/WEB-INF/includes/ambit-shared-dupJ1.jspf"
    assert frag.read_bytes() == BLOCK
    a = (repo / "webapp/accounts/a.jsp").read_bytes()
    assert plan["include_line"] in a
    assert b"safeTrim" not in a                      # the copy is gone
    assert b"<div>alpha</div>" in a                # neighbors untouched
    ok, evidence = expansion_equivalent(plan, repo, originals)
    assert ok, evidence
    assert "2/2" in evidence
    assert "--- a/webapp/accounts/a.jsp" in applied["patch"]
    assert "+++ b/webapp/WEB-INF/includes/ambit-shared-dupJ1.jspf" \
        in applied["patch"]


def test_same_file_two_copies(tmp_path):
    root = tmp_path / "repo"
    d = root / "webapp"
    d.mkdir(parents=True)
    page = (b"<%-- top --%>\n" + BLOCK
            + b"<div>middle, long enough to separate</div>\n" + BLOCK
            + b"<div>bottom</div>\n")
    (d / "twice.jsp").write_bytes(page)
    cl = cluster([("webapp/twice.jsp", 2),
                  ("webapp/twice.jsp", 8)], cid="dupJ2")
    plan = plan_merge_jsp(cl, root, webroot="webapp")
    assert plan["ok"], plan.get("reason")
    originals = {"webapp/twice.jsp": page}
    apply_merge_jsp(plan, root)
    edited = (d / "twice.jsp").read_bytes()
    assert edited.count(plan["include_line"]) == 2
    assert b"safeTrim" not in edited
    ok, evidence = expansion_equivalent(plan, root, originals)
    assert ok, evidence


def test_refuses_without_webroot_and_outside_webroot(tmp_path):
    repo = jsp_repo(tmp_path)
    plan = plan_merge_jsp(CL(), repo, webroot=None)
    assert not plan["ok"] and "webroot" in plan["reason"]
    plan = plan_merge_jsp(CL(), repo, webroot="othersite")
    assert not plan["ok"] and "webroot" in plan["reason"]


# ===========================================================================
# A dot webroot (webroot: "."): without a `webroot in (".", "")` case,
# `f.startswith(webroot + "/")` becomes `f.startswith("./")`, FALSE for
# every ordinary manifest path (nothing on disk is literally prefixed
# "./"), so EVERY cluster would be refused as "outside the declared
# webroot" even though every member is squarely inside the repo; and
# `f[len(webroot) + 1:]` would chop two bytes, so "WEB-INF/frames/x.jspf"
# would become "/B-INF/...". The tests below pin both edges.
# ===========================================================================

def dotroot_repo(tmp_path):
    """Same fixture shape as jsp_repo(), but the pages sit directly at the
    repo root -- the shape of a `webroot: "."` codelib config, where
    there is no `webapp/`-style subdirectory to descend into first."""
    root = tmp_path / "repo"
    d = root / "accounts"
    d.mkdir(parents=True)
    (d / "a.jsp").write_bytes(PAGE_A)
    (d / "b.jsp").write_bytes(PAGE_B)
    return root


DOT_CL = lambda: cluster([("accounts/a.jsp", 3), ("accounts/b.jsp", 4)])


def test_dot_webroot_is_the_repo_root_not_outside_webroot(tmp_path):
    """(a) webroot "." with ordinary manifest paths must NOT be refused as
    outside the webroot."""
    repo = dotroot_repo(tmp_path)
    plan = plan_merge_jsp(DOT_CL(), repo, webroot=".")
    assert plan["ok"], plan.get("reason")
    assert plan["shared_module"] == "WEB-INF/includes/ambit-shared-dupJ1.jspf"


def test_empty_string_webroot_refuses_it_is_not_a_dot_spelling(tmp_path):
    """an explicit "" is what an UNSET shell variable or an
    omitted flag looks like -- it is not a deliberate choice the way
    typing "." is. Only "." (and posixpath.normpath's other collapses of
    a dot spelling, tested below) is the documented
    repo-root spelling; "" must refuse exactly like webroot=None."""
    repo = dotroot_repo(tmp_path)
    plan = plan_merge_jsp(DOT_CL(), repo, webroot="")
    assert not plan["ok"] and "webroot" in plan["reason"]


def test_webroot_url_under_dot_root_does_not_chop_bytes(tmp_path):
    """(b) the context-relative URL for WEB-INF/frames/x.jspf under a dot
    webroot must be "/WEB-INF/frames/x.jspf" -- never "/B-INF/..." (the
    2-byte chop a naive `f[len(webroot) + 1:]` makes when webroot==".")."""
    from ambitgraph.merge_jsp import _webroot_url, _norm_webroot
    root = _norm_webroot(".")
    assert _webroot_url("WEB-INF/frames/x.jspf", root) \
        == "/WEB-INF/frames/x.jspf"
    root = _norm_webroot("")
    assert _webroot_url("WEB-INF/frames/x.jspf", root) \
        == "/WEB-INF/frames/x.jspf"


def test_dot_webroot_end_to_end_through_the_encoding_gate(tmp_path):
    """(b) integration form: a non-ASCII fragment drives the plan through
    _encoding_gate's per-file URL lookup. Under a dot webroot with pages at
    the repo root and web.xml already declaring UTF-8 for both extensions,
    every member URL resolves and the merge must succeed exactly as it does
    for a real subdirectory webroot."""
    root = tmp_path / "repo"
    root.mkdir()
    (root / "a.jsp").write_bytes(b"<%-- A --%>\n" + NA_BLOCK
                                 + b"<div>a</div>\n")
    (root / "b.jsp").write_bytes(b"<%-- B --%>\n<%-- x --%>\n" + NA_BLOCK
                                 + b"<div>b</div>\n")
    wi = root / "WEB-INF"
    wi.mkdir()
    (wi / "web.xml").write_bytes(WEB_XML_BOTH)
    cl = cluster([("a.jsp", 2), ("b.jsp", 3)], cid="dupJ9")
    plan = plan_merge_jsp(cl, root, webroot=".")
    assert plan["ok"], plan.get("reason")
    assert plan["shared_module"] == \
        "WEB-INF/includes/ambit-shared-dupJ9.jspf"
    assert "verified" in plan["encoding_note"]


# ===========================================================================
# _norm_webroot (symbols.py, re-exported by merge_jsp) runs
# posixpath.normpath itself, so every dot spelling --
# "./", ".//", "./.", and a Windows-typed ".\\" as well as "." and "" --
# collapses to the repo root; a check of only the two literal spellings
# would leave the rest building a non-"" `root` (the outside-webroot false
# refusal, the /B-INF byte chop). edges.py's resolve_target tolerates them
# because it runs posixpath.normpath on the fully-joined path at the END;
# merge_jsp.py uses `root` directly with no such trailing normpath, so the
# collapse has to happen in _norm_webroot.
# ===========================================================================

_DOT_FORMS = [".", "./", ".//", "./.", ".\\"]


def test_norm_webroot_closes_every_dot_spelling_A9():
    """Every dot-form must normalize to the repo root (""), not just the
    two literal spellings "." and ""."""
    from ambitgraph.merge_jsp import _norm_webroot
    for form in _DOT_FORMS:
        assert _norm_webroot(form) == "", f"{form!r} should be repo root"


def test_norm_webroot_real_subdirectory_canonicalizes_A10():
    """A real subdirectory webroot canonicalizes the same way
    regardless of stray slashes, a leading "./", a trailing "." segment,
    an internal "..", or a backslash spelling."""
    from ambitgraph.merge_jsp import _norm_webroot
    assert _norm_webroot("webapp") == "webapp"
    assert _norm_webroot("webapp/") == "webapp"
    assert _norm_webroot("./webapp") == "webapp"
    assert _norm_webroot("webapp/.") == "webapp"
    assert _norm_webroot("webapp\\") == "webapp"
    assert _norm_webroot("web/app//sub/../") == "web/app"


def test_root_join_never_leaks_a_spurious_dot_slash():
    """_root_join's own docstring promises no spurious leading "./" --
    true for every real call site (each passes an already-normalized root
    from _norm_webroot, which never returns a bare "."); the function also
    enforces its OWN promise independent of caller discipline, so called
    directly with a literal "." it does not build "./WEB-INF/web.xml".
    Defense in depth: treat "." the same as "" regardless of what the
    caller passed."""
    from ambitgraph.merge_jsp import _root_join
    assert _root_join(".", "WEB-INF/web.xml") == "WEB-INF/web.xml"
    assert _root_join("", "WEB-INF/web.xml") == "WEB-INF/web.xml"
    assert _root_join("webapp", "WEB-INF/web.xml") == \
        "webapp/WEB-INF/web.xml"


def test_every_dot_form_webroot_reaches_plan_merge_jsp_success(tmp_path):
    """End to end: every dot-form in the class, not just the literal ".",
    must let plan_merge_jsp succeed against a dot-root repo."""
    for i, form in enumerate(_DOT_FORMS):
        sub = tmp_path / f"case{i}"
        sub.mkdir()
        repo = dotroot_repo(sub)
        plan = plan_merge_jsp(DOT_CL(), repo, webroot=form)
        assert plan["ok"], f"{form!r}: {plan.get('reason')}"
        assert plan["shared_module"] == \
            "WEB-INF/includes/ambit-shared-dupJ1.jspf"


def test_norm_webroot_and_edges_resolve_target_agree_on_the_grid():
    """Mechanical parity: merge_jsp and edges.py must resolve the SAME
    context-relative URL to the SAME manifest file for every webroot
    spelling in the grid -- both modules
    independently compute their own notion of "webroot" from the same raw
    string; if they ever disagreed, a file merge_jsp treats as safely
    under the webroot could be one edges.py's own reference-resolution
    would place somewhere else.

    The backslash spelling (".\\") is deliberately OUT of this grid: it is
    exercised directly against _norm_webroot above, but edges.py's
    resolve_target has no backslash-to-slash step for the webroot --
    posixpath treats '\\' as an ordinary character, not a
    separator, so a raw backslash webroot does not self-heal there the way
    every forward-slash dot-form does via resolve_target's own trailing
    normpath call. Named here rather than silently excluded.
    """
    from ambitgraph.merge_jsp import _norm_webroot, _webroot_url, _under_root
    from ambitgraph.edges import resolve_target

    grid_files = ["a.jsp", "WEB-INF/frames/x.jspf", "dir/b.jspf"]
    webroots = [".", "", "./", ".//", "./.",
                "webapp", "webapp/", "./webapp",
                "webapp/.", "web/app", "web/app//sub/../"]
    mismatches = []
    for wr in webroots:
        root = _norm_webroot(wr)
        for f in grid_files:
            full = f if not root else f"{root}/{f}"
            if _under_root(root, full) is None:
                continue
            url = _webroot_url(full, root)
            got, ok = resolve_target(url, "irrelevant/src.jsp", wr, {full})
            if not ok or got != full:
                mismatches.append((wr, f, url, got, ok))
    assert mismatches == []


# ===========================================================================
# cli.py's _gate_page_args must handle the dot webroot too: a naive
# `root = webroot.strip("/") + "/"` under --webroot "." would build "./",
# which matches no ordinary manifest path, so the page list would be [],
# the compile-gate stage would read that as "no edited page could be
# expressed", and RESTORE an already-applied merge on the user's own
# working copy (rc=2, "would have run over nothing") even though the pages
# compile fine. It reuses merge_jsp's own _norm_webroot/_under_root/
# _webroot_url helpers, so cli.py and merge_jsp.py cannot diverge.
# ===========================================================================

def test_compile_gate_runs_under_a_dot_webroot(tmp_path, capsys):
    import json
    import sys
    from ambitgraph.cli import main
    repo = dotroot_repo(tmp_path)
    scan = tmp_path / "scan"
    (scan / "results").mkdir(parents=True)
    (scan / "results" / "duplication.json").write_text(
        json.dumps({"clusters": [DOT_CL()], "unanchored": [],
                    "too_short": [], "stats": {}}), encoding="utf-8")
    seen = tmp_path / "argv.json"
    gate = tmp_path / "gate.py"
    gate.write_text(
        "import json, sys\n"
        f"open(r'{seen}', 'w').write(json.dumps(sys.argv[1:]))\n"
        "sys.exit(0)\n", encoding="utf-8")
    rc = main(["merge", "--demo", "--scan", str(scan), "--repo", str(repo),
               "--cluster", "dupJ1", "--webroot", ".",
               "--jsp-compile-gate", f'"{sys.executable}" "{gate}"'])
    out = capsys.readouterr().out
    assert rc == 0, out
    argv = json.loads(seen.read_text(encoding="utf-8"))
    assert sorted(argv) == ["/accounts/a.jsp", "/accounts/b.jsp"], argv
    # the webroot ("." itself) must not appear as a literal path segment
    assert not any(a.startswith("/./") for a in argv), argv


def test_refuses_drifted_copies(tmp_path):
    root = tmp_path / "repo"
    d = root / "webapp"
    d.mkdir(parents=True)
    (d / "a.jsp").write_bytes(PAGE_A.replace(b"s.trim()", b"s.strip()"))
    (d / "b.jsp").write_bytes(PAGE_B)
    cl = cluster([("webapp/a.jsp", 3), ("webapp/b.jsp", 4)])
    plan = plan_merge_jsp(cl, root, webroot="webapp")
    assert not plan["ok"]
    assert "identical" in plan["reason"]


def test_refuses_when_common_block_is_tiny(tmp_path):
    root = tmp_path / "repo"
    d = root / "webapp"
    d.mkdir(parents=True)
    (d / "a.jsp").write_bytes(b"<%-- A --%>\n<p>same</p>\n<div>a</div>\n")
    (d / "b.jsp").write_bytes(b"<%-- B --%>\n<p>same</p>\n<span>b</span>\n")
    cl = cluster([("webapp/a.jsp", 2), ("webapp/b.jsp", 2)])
    plan = plan_merge_jsp(cl, root, webroot="webapp")
    assert not plan["ok"]
    assert "too small" in plan["reason"]


def test_refuses_overlapping_spans_in_one_file(tmp_path):
    # anchors on IDENTICAL lines whose grown windows collide: the growth is
    # simultaneous, so both windows swallow the same region
    root = tmp_path / "repo"
    d = root / "webapp"
    d.mkdir(parents=True)
    page = b"<p>x</p>\n" * 5
    (d / "one.jsp").write_bytes(page)
    cl = cluster([("webapp/one.jsp", 2),
                  ("webapp/one.jsp", 3)], cid="dupJ3")
    plan = plan_merge_jsp(cl, root, webroot="webapp")
    assert not plan["ok"]
    assert "overlap" in plan["reason"]


def test_crlf_files_stay_crlf_and_equivalent(tmp_path):
    root = tmp_path / "repo"
    d = root / "webapp"
    d.mkdir(parents=True)
    a = PAGE_A.replace(b"\n", b"\r\n")
    b = PAGE_B.replace(b"\n", b"\r\n")
    (d / "a.jsp").write_bytes(a)
    (d / "b.jsp").write_bytes(b)
    cl = cluster([("webapp/a.jsp", 3), ("webapp/b.jsp", 4)])
    plan = plan_merge_jsp(cl, root, webroot="webapp")
    assert plan["ok"], plan.get("reason")
    assert plan["include_line"].endswith(b"\r\n")
    originals = {"webapp/a.jsp": a, "webapp/b.jsp": b}
    apply_merge_jsp(plan, root)
    edited = (d / "a.jsp").read_bytes()
    assert b"\r\n" in edited and b"safeTrim" not in edited
    ok, evidence = expansion_equivalent(plan, root, originals)
    assert ok, evidence


def test_cli_merge_routes_jsp_end_to_end(tmp_path, capsys):
    # the full four-step JSP flow through the CLI: deterministic, no LLM
    # stage, artifacts written, working copy edited, live equivalence proven
    import json
    from ambitgraph.cli import main

    repo = jsp_repo(tmp_path)
    scan = tmp_path / "scan"
    (scan / "results").mkdir(parents=True)
    (scan / "results" / "duplication.json").write_text(
        json.dumps({"clusters": [CL()], "unanchored": [], "too_short": [],
                    "stats": {}}), encoding="utf-8")
    rc = main(["merge", "--demo", "--scan", str(scan), "--repo", str(repo),
               "--cluster", "dupJ1", "--webroot", "webapp"])
    out = capsys.readouterr().out
    assert rc == 0, out
    assert "4/4" in out
    art = scan / "merge-dupJ1"
    assert (art / "merge-report.html").exists()
    assert (art / "change.patch").exists()
    edited = (repo / "webapp/accounts/a.jsp").read_bytes()
    assert b'ambit-shared-dupJ1.jspf" %>' in edited
    html = (art / "merge-report.html").read_text(encoding="utf-8")
    assert "byte-identical" in html
    assert "expansion" in html.lower()
    # no phantom promises: this flow generates no characterization tests
    assert "characterization tests ship alongside" not in html


def test_cli_merge_jsp_without_webroot_refuses(tmp_path, capsys):
    import json
    from ambitgraph.cli import main

    repo = jsp_repo(tmp_path)
    scan = tmp_path / "scan"
    (scan / "results").mkdir(parents=True)
    (scan / "results" / "duplication.json").write_text(
        json.dumps({"clusters": [CL()], "unanchored": [], "too_short": [],
                    "stats": {}}), encoding="utf-8")
    rc = main(["merge", "--demo", "--scan", str(scan), "--repo", str(repo),
               "--cluster", "dupJ1"])
    out = capsys.readouterr().out
    assert rc != 0
    assert "webroot" in out


def test_refuses_fragment_with_relative_nested_include(tmp_path):
    # a RELATIVE <%@ include %> path inside the moved block resolves against
    # the file it sits in — moving it into WEB-INF/includes/ silently
    # repoints it. Context-relative ("/...") paths are location-independent
    # and stay mergeable.
    root = tmp_path / "repo"
    d = root / "webapp" / "reports"
    d.mkdir(parents=True)
    block = (b'<%@ include file="common/db.jsp" %>\n'
             b"<%!\n"
             b"private int one() { return 1; }\n"
             b"%>\n")
    (d / "a.jsp").write_bytes(b"<%-- A --%>\n" + block + b"<div>a</div>\n")
    (d / "b.jsp").write_bytes(b"<%-- B two --%>\n<%-- lines --%>\n" + block
                              + b"<div>b</div>\n")
    cl = cluster([("webapp/reports/a.jsp", 2),
                  ("webapp/reports/b.jsp", 3)], cid="dupJ4")
    plan = plan_merge_jsp(cl, root, webroot="webapp")
    assert not plan["ok"]
    assert "relative" in plan["reason"].lower()


# --- fragment content classes ------------------------------

def test_refuses_single_quoted_relative_include(tmp_path):
    root = tmp_path / "repo"
    d = root / "webapp" / "reports"
    d.mkdir(parents=True)
    block = (b"<%@ include file='common/db.jsp' %>\n"
             b"<%!\n"
             b"private int one() { return 1; }\n"
             b"%>\n")
    (d / "a.jsp").write_bytes(b"<%-- A --%>\n" + block + b"<div>a</div>\n")
    (d / "b.jsp").write_bytes(b"<%-- B two --%>\n<%-- lines --%>\n" + block
                              + b"<div>b</div>\n")
    cl = cluster([("webapp/reports/a.jsp", 2),
                  ("webapp/reports/b.jsp", 3)], cid="dupJ5")
    plan = plan_merge_jsp(cl, root, webroot="webapp")
    assert not plan["ok"]
    assert "relative" in plan["reason"].lower()


def test_refuses_non_ascii_outside_comments(tmp_path):
    # the fragment lands in a .jspf whose encoding the container resolves
    # SEPARATELY (pageEncoding / property groups usually cover *.jsp only):
    # non-ASCII bytes outside translation-stripped comments can decode
    # differently there — mojibake behind a green byte-for-byte proof
    root = tmp_path / "repo"
    d = root / "webapp"
    d.mkdir(parents=True)
    block = (b"<%!\n"
             b"private String label() { return \"Universit\xc3\xa9\"; }\n"
             b"%>\n")
    (d / "a.jsp").write_bytes(b"<%-- A --%>\n" + block + b"<div>a</div>\n")
    (d / "b.jsp").write_bytes(b"<%-- B --%>\n<%-- x --%>\n" + block
                              + b"<div>b</div>\n")
    cl = cluster([("webapp/a.jsp", 2), ("webapp/b.jsp", 3)],
                 cid="dupJ6")
    plan = plan_merge_jsp(cl, root, webroot="webapp")
    assert not plan["ok"]
    assert "ascii" in plan["reason"].lower()


def test_allows_non_ascii_inside_jsp_comments(tmp_path):
    # JSP comments are stripped at translation — a differently-decoded
    # comment cannot reach behavior (a non-ASCII word in a
    # comment banner)
    root = tmp_path / "repo"
    d = root / "webapp"
    d.mkdir(parents=True)
    block = (b"<%-- the M\xc3\xb6bius strip index --%>\n"
             b"<%!\n"
             b"private int one() { return 1; }\n"
             b"%>\n")
    (d / "a.jsp").write_bytes(b"<%-- A --%>\n" + block + b"<div>a</div>\n")
    (d / "b.jsp").write_bytes(b"<%-- B --%>\n<%-- x --%>\n" + block
                              + b"<div>b</div>\n")
    cl = cluster([("webapp/a.jsp", 2), ("webapp/b.jsp", 3)],
                 cid="dupJ7")
    plan = plan_merge_jsp(cl, root, webroot="webapp")
    assert plan["ok"], plan.get("reason")


def test_refuses_exotic_line_terminators(tmp_path):
    # the scanner numbers lines Unicode-style (U+2028/U+0085 break lines);
    # the merger must refuse files where the two numberings could diverge
    root = tmp_path / "repo"
    d = root / "webapp"
    d.mkdir(parents=True)
    weird = b"<%-- head\xe2\x80\xa8tail --%>\n"      # U+2028 inside line 1
    (d / "a.jsp").write_bytes(weird + PAGE_A)
    (d / "b.jsp").write_bytes(weird + PAGE_B)
    cl = cluster([("webapp/a.jsp", 4), ("webapp/b.jsp", 5)])
    plan = plan_merge_jsp(cl, root, webroot="webapp")
    assert not plan["ok"]
    assert "terminator" in plan["reason"].lower()


def test_refuses_divergent_existing_fragment(tmp_path):
    root = tmp_path / "repo"
    jsp_repo(tmp_path)
    frag = root / "webapp/WEB-INF/includes/ambit-shared-dupJ1.jspf"
    frag.parent.mkdir(parents=True)
    frag.write_bytes(b"something else entirely\n")
    plan = plan_merge_jsp(CL(), root, webroot="webapp")
    assert not plan["ok"]
    assert "already exists" in plan["reason"]


def test_failed_rerun_clears_stale_success_artifacts(tmp_path, capsys):
    # a stale success report must never keep telling the cockpit "merged"
    # after a later run on the same cluster refused or failed
    import json
    from ambitgraph.cli import main

    repo = jsp_repo(tmp_path)
    scan = tmp_path / "scan"
    (scan / "results").mkdir(parents=True)
    (scan / "results" / "duplication.json").write_text(
        json.dumps({"clusters": [CL()], "unanchored": [], "too_short": [],
                    "stats": {}}), encoding="utf-8")
    argv = ["merge", "--demo", "--scan", str(scan), "--repo", str(repo),
            "--cluster", "dupJ1", "--webroot", "webapp"]
    assert main(argv) == 0
    report = scan / "merge-dupJ1" / "merge-report.html"
    assert report.exists()
    # second run: the working copy is already merged, so the plan refuses
    # (anchor lines no longer match) — the stale success report must be gone
    rc = main(argv)
    capsys.readouterr()
    assert rc != 0
    assert not report.exists()
    assert not (scan / "merge-dupJ1" / "change.patch").exists()


def test_mid_apply_crash_restores_everything(tmp_path, capsys, monkeypatch):
    import json
    import ambitgraph.merge_jsp as mj
    from ambitgraph.cli import main

    repo = jsp_repo(tmp_path)
    before = {f: (repo / f).read_bytes()
              for f in ("webapp/accounts/a.jsp", "webapp/accounts/b.jsp")}
    scan = tmp_path / "scan"
    (scan / "results").mkdir(parents=True)
    (scan / "results" / "duplication.json").write_text(
        json.dumps({"clusters": [CL()], "unanchored": [], "too_short": [],
                    "stats": {}}), encoding="utf-8")

    real_apply = mj.apply_merge_jsp

    def half_apply(plan, r):
        real_apply(plan, r)                      # mutate the working copy…
        raise OSError("disk full mid-apply")     # …then die before returning

    monkeypatch.setattr(mj, "apply_merge_jsp", half_apply)
    rc = main(["merge", "--demo", "--scan", str(scan), "--repo", str(repo),
               "--cluster", "dupJ1", "--webroot", "webapp"])
    out = capsys.readouterr().out
    assert rc != 0
    assert "RESTORED" in out
    for f, data in before.items():
        assert (repo / f).read_bytes() == data, f
    assert not (repo / "webapp/WEB-INF/includes/ambit-shared-dupJ1.jspf").exists()
    assert not (scan / "merge-dupJ1" / "merge-report.html").exists()


def test_refuses_non_jsp_members(tmp_path):
    repo = jsp_repo(tmp_path)
    cl = CL()
    cl["members"][1]["file"] = "webapp/accounts/b.sql"
    cl["members"][1]["anchor"] = "webapp/accounts/b.sql::safeTrim"
    plan = plan_merge_jsp(cl, repo, webroot="webapp")
    assert not plan["ok"]
    assert ".jsp" in plan["reason"]


# --- the *.jspf encoding unlock ---------------------------------------
# A non-ASCII fragment needs a PROOF, not a blanket refusal: the
# fragment must be valid
# UTF-8, every member page must provably decode as UTF-8, and *.jspf must be
# declared UTF-8 — verified when web.xml already says so, ADDED INSIDE the
# reviewable change set when absent, refused when conflicting.

NA_BLOCK = (b"<%!\n"
            b"// labels \xe2\x86\x92 arrows in code comments\n"
            b"private String label() { return \"Universit\xc3\xa9\"; }\n"
            b"%>\n")

WEB_XML_BOTH = (b'<?xml version="1.0" encoding="UTF-8"?>\n'
                b'<web-app>\n'
                b'    <jsp-config>\n'
                b'        <jsp-property-group>\n'
                b'            <url-pattern>*.jsp</url-pattern>\n'
                b'            <url-pattern>*.jspf</url-pattern>\n'
                b'            <page-encoding>UTF-8</page-encoding>\n'
                b'        </jsp-property-group>\n'
                b'    </jsp-config>\n'
                b'</web-app>\n')

WEB_XML_JSP_ONLY = (b'<?xml version="1.0" encoding="UTF-8"?>\n'
                    b'<web-app>\n'
                    b'    <jsp-config>\n'
                    b'        <jsp-property-group>\n'
                    b'            <url-pattern>*.jsp</url-pattern>\n'
                    b'            <page-encoding>UTF-8</page-encoding>\n'
                    b'        </jsp-property-group>\n'
                    b'    </jsp-config>\n'
                    b'</web-app>\n')


def na_repo(tmp_path, web_xml=None, block=NA_BLOCK, page_directive=b""):
    root = tmp_path / "repo"
    d = root / "webapp"
    d.mkdir(parents=True)
    (d / "a.jsp").write_bytes(page_directive + b"<%-- A --%>\n" + block
                              + b"<div>a</div>\n")
    (d / "b.jsp").write_bytes(page_directive + b"<%-- B --%>\n<%-- x --%>\n"
                              + block + b"<div>b</div>\n")
    if web_xml is not None:
        wi = root / "webapp" / "WEB-INF"
        wi.mkdir(parents=True)
        (wi / "web.xml").write_bytes(web_xml)
    off = 1 if page_directive else 0
    return root, cluster([("webapp/a.jsp", 2 + off),
                          ("webapp/b.jsp", 3 + off)], cid="dupJ8")


def test_non_ascii_allowed_when_web_xml_covers_both(tmp_path):
    root, cl = na_repo(tmp_path, web_xml=WEB_XML_BOTH)
    plan = plan_merge_jsp(cl, root, webroot="webapp")
    assert plan["ok"], plan.get("reason")
    # nothing to add — web.xml already declares it; the evidence says so
    assert plan.get("web_xml") is None
    assert "web.xml" in plan["encoding_note"]
    assert "UTF-8" in plan["encoding_note"]
    originals = {f: (root / f).read_bytes()
                 for f in ("webapp/a.jsp", "webapp/b.jsp")}
    apply_merge_jsp(plan, root)
    ok, evidence = expansion_equivalent(plan, root, originals)
    assert ok, evidence
    frag = root / "webapp/WEB-INF/includes/ambit-shared-dupJ8.jspf"
    assert frag.read_bytes() == NA_BLOCK


def test_non_ascii_adds_jspf_group_inside_change_set(tmp_path):
    root, cl = na_repo(tmp_path, web_xml=WEB_XML_JSP_ONLY)
    plan = plan_merge_jsp(cl, root, webroot="webapp")
    assert plan["ok"], plan.get("reason")
    wx = plan["web_xml"]
    assert wx["file"] == "webapp/WEB-INF/web.xml"
    assert b"*.jspf" in wx["new"]
    assert "ADDS" in plan["encoding_note"]
    originals = {f: (root / f).read_bytes()
                 for f in ("webapp/a.jsp", "webapp/b.jsp")}
    applied = apply_merge_jsp(plan, root)
    # the property group landed INSIDE the reviewable change set
    new_xml = (root / "webapp/WEB-INF/web.xml").read_bytes()
    assert b"<url-pattern>*.jspf</url-pattern>" in new_xml
    assert new_xml.index(b"*.jspf") < new_xml.index(b"</jsp-config>")
    assert "web.xml" in applied["patch"]
    assert "+            <url-pattern>*.jspf</url-pattern>" \
        in applied["patch"]
    ok, evidence = expansion_equivalent(plan, root, originals)
    assert ok, evidence


def test_non_ascii_group_added_without_existing_jsp_config(tmp_path):
    # members carry their own pageEncoding; web.xml exists but has no
    # jsp-config at all — the whole block is created before </web-app>
    bare = (b'<?xml version="1.0" encoding="UTF-8"?>\n'
            b'<web-app>\n</web-app>\n')
    root, cl = na_repo(tmp_path, web_xml=bare,
                       page_directive=b'<%@ page pageEncoding="UTF-8" %>\n')
    plan = plan_merge_jsp(cl, root, webroot="webapp")
    assert plan["ok"], plan.get("reason")
    assert b"<jsp-config>" in plan["web_xml"]["new"]
    apply_merge_jsp(plan, root)
    new_xml = (root / "webapp/WEB-INF/web.xml").read_bytes()
    assert new_xml.index(b"*.jspf") < new_xml.index(b"</web-app>")


def test_non_ascii_member_page_not_utf8_refuses(tmp_path):
    root, cl = na_repo(
        tmp_path, web_xml=WEB_XML_BOTH,
        page_directive=b'<%@ page pageEncoding="ISO-8859-1" %>\n')
    plan = plan_merge_jsp(cl, root, webroot="webapp")
    assert not plan["ok"]
    assert "ISO-8859-1" in plan["reason"]


def test_non_ascii_undeclared_pages_refuse(tmp_path):
    # no web.xml, no directives: the container default (ISO-8859-1) applies
    # to the pages — declaring the fragment UTF-8 would decode the SAME
    # bytes differently; the refusal reason keeps its 'ascii' hook
    root, cl = na_repo(tmp_path, web_xml=None)
    plan = plan_merge_jsp(cl, root, webroot="webapp")
    assert not plan["ok"]
    assert "ascii" in plan["reason"].lower()


def test_non_ascii_invalid_utf8_fragment_refuses(tmp_path):
    bad = (b"<%!\n"
           b"private String s() { return \"caf\xe9\"; }\n"     # latin-1 e9
           b"%>\n")
    root, cl = na_repo(tmp_path, web_xml=WEB_XML_BOTH, block=bad)
    plan = plan_merge_jsp(cl, root, webroot="webapp")
    assert not plan["ok"]
    assert "UTF-8" in plan["reason"]


def test_conflicting_jspf_declaration_refuses(tmp_path):
    conflicting = WEB_XML_BOTH.replace(
        b"<url-pattern>*.jsp</url-pattern>\n"
        b'            <url-pattern>*.jspf</url-pattern>',
        b"<url-pattern>*.jsp</url-pattern>")
    conflicting = conflicting.replace(
        b"</jsp-config>",
        b"    <jsp-property-group>\n"
        b"            <url-pattern>*.jspf</url-pattern>\n"
        b"            <page-encoding>ISO-8859-1</page-encoding>\n"
        b"        </jsp-property-group>\n"
        b"    </jsp-config>")
    root, cl = na_repo(tmp_path, web_xml=conflicting)
    plan = plan_merge_jsp(cl, root, webroot="webapp")
    assert not plan["ok"]
    assert "jspf" in plan["reason"].lower()


def test_ascii_fragment_never_touches_web_xml(tmp_path):
    # the unlock concerns non-ASCII fragments ONLY: an all-ASCII merge plans
    # no web.xml edit even when the tree lacks every declaration
    repo = jsp_repo(tmp_path)
    plan = plan_merge_jsp(CL(), repo, webroot="webapp")
    assert plan["ok"], plan.get("reason")
    assert plan.get("web_xml") is None


def test_web_xml_edit_restored_on_red(tmp_path, capsys, monkeypatch):
    import json
    import ambitgraph.merge_jsp as mj
    from ambitgraph.cli import main

    root, cl = na_repo(tmp_path, web_xml=WEB_XML_JSP_ONLY)
    xml_before = (root / "webapp/WEB-INF/web.xml").read_bytes()
    scan = tmp_path / "scan"
    (scan / "results").mkdir(parents=True)
    (scan / "results" / "duplication.json").write_text(
        json.dumps({"clusters": [cl], "unanchored": [], "too_short": [],
                    "stats": {}}), encoding="utf-8")
    monkeypatch.setattr(mj, "expansion_equivalent",
                        lambda plan, repo, originals: (False, "forced red"))
    rc = main(["merge", "--demo", "--scan", str(scan), "--repo", str(root),
               "--cluster", "dupJ8", "--webroot", "webapp"])
    out = capsys.readouterr().out
    assert rc != 0
    assert "RESTORED" in out
    assert (root / "webapp/WEB-INF/web.xml").read_bytes() == xml_before
    assert not (root / "webapp/WEB-INF/includes/ambit-shared-dupJ8.jspf").exists()


def test_commented_out_directive_never_counts_as_encoding_proof(tmp_path):
    # Jasper does not process directives inside <%-- --%> comments — a
    # commented-out pageEncoding must never fake a UTF-8 proof: a search of
    # RAW bytes would let a commented-out directive spoof it
    fake = b'<%-- disabled: <%@ page pageEncoding="UTF-8" %> --%>\n'
    root, cl = na_repo(tmp_path, web_xml=WEB_XML_JSP_ONLY.replace(
        b"*.jsp</url-pattern>", b"*.jspf</url-pattern>"),
        page_directive=fake)
    # web.xml covers only *.jspf; the pages' sole "directive" is commented
    # out, so their REAL encoding is the ISO-8859-1 container default
    plan = plan_merge_jsp(cl, root, webroot="webapp")
    assert not plan["ok"], "a commented-out directive spoofed the proof"
    assert "ascii" in plan["reason"].lower() \
        or "encoding" in plan["reason"].lower()


def test_custom_out_still_records_the_merge_in_the_scan_dir(tmp_path, capsys):
    # 'merged' = <scan>/merge-<id>/merge-report.html — the cockpit AND the
    # Accept-All work list both read that record. A custom --out must not
    # hide a success from it, or a merged cluster would keep being handed
    # to the IDE chat as still needing its merge
    import json
    from ambitgraph.cli import main

    repo = jsp_repo(tmp_path)
    scan = tmp_path / "scan"
    (scan / "results").mkdir(parents=True)
    (scan / "results" / "duplication.json").write_text(
        json.dumps({"clusters": [CL()], "unanchored": [], "too_short": [],
                    "stats": {}}), encoding="utf-8")
    custom = tmp_path / "elsewhere" / "art"
    rc = main(["merge", "--demo", "--scan", str(scan), "--repo", str(repo),
               "--cluster", "dupJ1", "--webroot", "webapp",
               "--out", str(custom)])
    assert rc == 0, capsys.readouterr().out
    assert (custom / "merge-report.html").exists()
    # the scan-dir record exists too — the conventions stay one
    assert (scan / "merge-dupJ1" / "merge-report.html").exists()
    assert (scan / "merge-dupJ1" / "change.patch").exists()


def test_cli_evidence_names_the_encoding_story(tmp_path, capsys):
    import json
    from ambitgraph.cli import main

    root, cl = na_repo(tmp_path, web_xml=WEB_XML_BOTH)
    scan = tmp_path / "scan"
    (scan / "results").mkdir(parents=True)
    (scan / "results" / "duplication.json").write_text(
        json.dumps({"clusters": [cl], "unanchored": [], "too_short": [],
                    "stats": {}}), encoding="utf-8")
    rc = main(["merge", "--demo", "--scan", str(scan), "--repo", str(root),
               "--cluster", "dupJ8", "--webroot", "webapp"])
    assert rc == 0, capsys.readouterr().out
    html = (scan / "merge-dupJ8" / "merge-report.html") \
        .read_text(encoding="utf-8")
    assert "UTF-8" in html                 # the encoding proof is surface


# ── a directive inside an open construct is LITERAL JAVA ──────────────────
# (an include directive inside it rides into the generated servlet as
# literal text, and the page 500s on every request: Jasper honors
# <%@ include %> only at JSP top level.)

def _mid_construct_repo(tmp_path, tail_a, tail_b):
    root = tmp_path / "repo"
    d = root / "webapp" / "accounts"
    d.mkdir(parents=True)

    def page(head, tail):
        return (b"<%@ page pageEncoding=\"UTF-8\" %>\n"
                b"<%!\n"
                + head +                # differing head declaration
                b"}\n"                  # the bare-} window start
                b"private String swX(String s) {\n"
                b"  return s.trim();\n"
                b"}\n"
                b"private int swY() {\n"
                b"  return 9;\n"
                b"}\n"
                b"%>\n"
                + tail)                 # differing tail
    (d / "c.jsp").write_bytes(page(b"private int ua() {\n", tail_a))
    (d / "d.jsp").write_bytes(page(b"private long ub() {\n", tail_b))
    return root


def test_plan_refuses_a_window_that_starts_mid_construct(tmp_path):
    # the identical window's every line sits inside the open <%! %> block
    # (its first line is a bare `}`) — there is NO top-level line to
    # shrink to, so the plan must REFUSE, naming the construct
    root = _mid_construct_repo(tmp_path, b"<div>gamma</div>\n",
                               b"<div>delta</div>\n")
    cl = cluster([("webapp/accounts/c.jsp", 5),
                  ("webapp/accounts/d.jsp", 5)])
    plan = plan_merge_jsp(cl, root, webroot="webapp")
    assert not plan["ok"]
    assert "<%!" in plan["reason"]
    assert "top level" in plan["reason"]


def test_plan_shrinks_the_window_start_to_top_level(tmp_path):
    root = tmp_path / "repo"
    d = root / "webapp" / "accounts"
    d.mkdir(parents=True)
    def page(head, tail):
        return (b"<%@ page pageEncoding=\"UTF-8\" %>\n"
                b"<%!\n"
                + head +                # differing head declaration
                b"}\n"
                b"%>\n"
                b"<p>one</p>\n"
                b"<p>two</p>\n"
                b"<p>three</p>\n"
                b"<p>four</p>\n"
                + tail)                 # differing tail
    (d / "e.jsp").write_bytes(page(b"private int ue() { return 7;\n",
                                   b"<div>e</div>\n"))
    (d / "f.jsp").write_bytes(page(b"private int uf() { return 8;\n",
                                   b"<div>f</div>\n"))
    # anchors on "<p>one</p>" (line 6 in both); the identical window grows
    # UP through `%>` and the bare `}` into the open <%! block — the plan
    # must shrink the start back DOWN to the first line that is top level
    # in every member, and still have >= MIN_LINES
    cl = cluster([("webapp/accounts/e.jsp", 6),
                  ("webapp/accounts/f.jsp", 6)])
    plan = plan_merge_jsp(cl, root, webroot="webapp")
    assert plan["ok"], plan.get("reason")
    frag = plan["fragment"]
    assert frag.startswith(b"<p>one</p>")
    assert b"%>" not in frag
    assert all(s["start"] == 5 for s in plan["edits"])   # 0-based line 6


def test_jsp_flow_compile_gate_red_restores_and_writes_no_record(tmp_path,
                                                                 capsys):
    # the member-compile proof stage (the Jasper reality check): a failing
    # gate means RESTORE and NO success record anywhere — success must
    # never precede the final gate
    import json
    import sys
    from ambitgraph.cli import main

    repo = jsp_repo(tmp_path)
    scan = tmp_path / "scan"
    (scan / "results").mkdir(parents=True)
    (scan / "results" / "duplication.json").write_text(
        json.dumps({"clusters": [CL()], "unanchored": [], "too_short": [],
                    "stats": {}}), encoding="utf-8")
    gate = tmp_path / "gate.py"
    log = tmp_path / "gate-args.txt"
    gate.write_text(
        "import sys, pathlib\n"
        f"pathlib.Path({str(log)!r}).write_text(' '.join(sys.argv[1:]))\n"
        "sys.exit(1)\n", encoding="utf-8")
    cmd = f'"{sys.executable}" "{gate.as_posix()}"'
    rc = main(["merge", "--demo", "--scan", str(scan), "--repo", str(repo),
               "--cluster", "dupJ1", "--webroot", "webapp",
               "--jsp-compile-gate", cmd])
    out = capsys.readouterr().out
    assert rc != 0
    assert "RESTORED" in out
    # the gate really saw both edited members
    assert "a.jsp" in log.read_text() and "b.jsp" in log.read_text()
    # the working copy is back to the originals, fragment gone
    assert (repo / "webapp/accounts/a.jsp").read_bytes() == PAGE_A
    assert not list((repo / "webapp").glob("WEB-INF/includes/*.jspf"))
    # and NO success record anywhere: no report marker, no merged_map row
    assert not (scan / "merge-dupJ1" / "merge-report.html").exists()
    mm = scan / "map" / "merged_map.json"
    assert (not mm.exists()
            or all(r.get("cluster_id") != "dupJ1"
                   for r in json.loads(mm.read_text())["clusters"]))


def test_jsp_flow_compile_gate_green_and_honest_skip(tmp_path, capsys):
    import json
    import sys
    from ambitgraph.cli import main

    repo = jsp_repo(tmp_path)
    scan = tmp_path / "scan"
    (scan / "results").mkdir(parents=True)
    (scan / "results" / "duplication.json").write_text(
        json.dumps({"clusters": [CL()], "unanchored": [], "too_short": [],
                    "stats": {}}), encoding="utf-8")
    gate = tmp_path / "gate.py"
    gate.write_text("import sys\nsys.exit(0)\n", encoding="utf-8")
    # NATIVE path separators on purpose: on Windows this is a
    # backslash path, which POSIX shlex.split silently EATS, turning a
    # working command into 'gate rejected' — the
    # split must leave backslashes alone
    cmd = f'"{sys.executable}" "{gate}"'
    rc = main(["merge", "--demo", "--scan", str(scan), "--repo", str(repo),
               "--cluster", "dupJ1", "--webroot", "webapp",
               "--jsp-compile-gate", cmd])
    out = capsys.readouterr().out
    assert rc == 0, out
    report = (scan / "merge-dupJ1" / "merge-report.html").read_text(
        encoding="utf-8")
    assert "compile" in report.lower()
    # and WITHOUT the flag, the stage says so honestly instead of
    # silently passing (restore the originals first — a second merge over
    # already-consolidated pages would refuse before reaching the stage)
    (repo / "webapp" / "accounts" / "a.jsp").write_bytes(PAGE_A)
    (repo / "webapp" / "accounts" / "b.jsp").write_bytes(PAGE_B)
    frag = list((repo / "webapp").glob("WEB-INF/includes/*.jspf"))
    for p in frag:
        p.unlink()
    rc2 = main(["merge", "--demo", "--scan", str(scan), "--repo", str(repo),
                "--cluster", "dupJ1", "--webroot", "webapp"])
    assert rc2 == 0
    assert "no compile gate configured" in \
        (scan / "merge-dupJ1" / "merge-report.html").read_text(
            encoding="utf-8")


def test_jsp_flow_refuses_a_residue_cluster(tmp_path, capsys):
    # merging two pure wrappers of the same landed fragment = wrapping a
    # wrapper; the flow refuses with the real reason
    import json
    from ambitgraph.cli import main
    repo = jsp_repo(tmp_path)
    scan = tmp_path / "scan"
    (scan / "results").mkdir(parents=True)
    cl = CL()
    cl["residue_of"] = "/WEB-INF/includes/ambit-shared-dup586.jspf"
    (scan / "results" / "duplication.json").write_text(
        json.dumps({"clusters": [cl], "unanchored": [], "too_short": [],
                    "stats": {}}), encoding="utf-8")
    rc = main(["merge", "--demo", "--scan", str(scan), "--repo", str(repo),
               "--cluster", "dupJ1", "--webroot", "webapp"])
    out = capsys.readouterr().out
    assert rc != 0
    assert "residue" in out and "ambit-shared-dup586" in out


def test_the_compile_gate_receives_context_relative_page_paths(tmp_path,
                                                               capsys):
    """The gate is the user-supplied Jasper command; its paths are the ones
    Jasper understands — context-relative to the web app root, leading
    slash — not repo-relative.

    A repo-relative path such as `webapp/accounts/a.jsp` would resolve under
    the webroot to `webapp/webapp/accounts/...`, find nothing, and fail, and
    the flow would RESTORE a merge whose pages compile perfectly — a
    FALSE RED no real gate could pass. So this test pins what the gate is
    HANDED, not merely that it ran.
    """
    import json
    import sys
    from ambitgraph.cli import main
    repo = jsp_repo(tmp_path)
    scan = tmp_path / "scan"
    (scan / "results").mkdir(parents=True)
    (scan / "results" / "duplication.json").write_text(
        json.dumps({"clusters": [CL()], "unanchored": [], "too_short": [],
                    "stats": {}}), encoding="utf-8")
    # a gate that RECORDS what it was handed, then passes
    seen = tmp_path / "argv.json"
    gate = tmp_path / "gate.py"
    gate.write_text(
        "import json, sys\n"
        f"open(r'{seen}', 'w').write(json.dumps(sys.argv[1:]))\n"
        "sys.exit(0)\n", encoding="utf-8")
    rc = main(["merge", "--demo", "--scan", str(scan), "--repo", str(repo),
               "--cluster", "dupJ1", "--webroot", "webapp",
               "--jsp-compile-gate", f'"{sys.executable}" "{gate}"'])
    assert rc == 0, capsys.readouterr().out
    argv = json.loads(seen.read_text(encoding="utf-8"))
    assert argv == ["/accounts/a.jsp", "/accounts/b.jsp"], argv
    # the webroot must not appear at all — that doubling IS the bug
    assert not any("webapp" in a for a in argv), argv


def test_the_gate_is_handed_pages_only_never_web_xml(tmp_path):
    """A JSP page gate translates PAGES. web.xml (edited when a non-ASCII
    fragment needs its *.jspf UTF-8 property group) is not a page, and
    handing it to Jasper is a guaranteed parse error — another false red.
    """
    from ambitgraph.cli import _gate_page_args
    edits = [{"file": "webapp/accounts/a.jsp"},
             {"file": "webapp/WEB-INF/web.xml"},
             {"file": "webapp/b.jsp"}]
    assert _gate_page_args(edits, "webapp") == ["/accounts/a.jsp", "/b.jsp"]


def test_gate_args_tolerate_a_webroot_with_slashes_or_dot(tmp_path):
    from ambitgraph.cli import _gate_page_args
    edits = [{"file": "web/app/accounts/a.jsp"}]
    assert _gate_page_args(edits, "web/app") == ["/accounts/a.jsp"]
    assert _gate_page_args(edits, "web/app/") == ["/accounts/a.jsp"]
    # a member outside the declared webroot cannot be made context-relative;
    # the planner refuses those upstream, so this is belt and braces
    assert _gate_page_args([{"file": "other/x.jsp"}], "web/app") == []


def test_a_page_name_with_a_cmd_exe_character_is_found_on_windows_only():
    from ambitgraph.cli import _cmd_unsafe_page
    pages = ["/accounts/b.jsp", "/accounts/a&x.jsp"]
    assert _cmd_unsafe_page(pages, platform="win32") == ("/accounts/a&x.jsp", "&")
    assert _cmd_unsafe_page(["/accounts/50%.jsp"], platform="win32") == (
        "/accounts/50%.jsp", "%")
    assert _cmd_unsafe_page(["/accounts/b.jsp", "/my pages/c.jsp"],
                            platform="win32") is None
    assert _cmd_unsafe_page(pages, platform="linux") is None


def test_a_page_name_cmd_exe_reads_as_syntax_is_refused_before_anything_runs(
        tmp_path, capsys, monkeypatch):
    """On Windows a .bat or .cmd compile gate runs through cmd.exe, which
    reads the page names after it, so a name holding a character cmd.exe
    treats specially could start another command. Such a merge is refused
    before it edits a file or runs the gate, so nothing needs putting back.
    The Windows rule is selected here whatever machine runs the test."""
    import json
    import sys
    import ambitgraph.cli as cli
    from ambitgraph.cli import main

    repo = tmp_path / "repo"
    pages = repo / "webapp" / "accounts"
    pages.mkdir(parents=True)
    (pages / "a&x.jsp").write_bytes(PAGE_A)
    (pages / "b.jsp").write_bytes(PAGE_B)
    scan = tmp_path / "scan"
    (scan / "results").mkdir(parents=True)
    members = cluster([("webapp/accounts/a&x.jsp", 3), ("webapp/accounts/b.jsp", 4)])
    (scan / "results" / "duplication.json").write_text(
        json.dumps({"clusters": [members], "unanchored": [], "too_short": [],
                    "stats": {}}), encoding="utf-8")
    ran = tmp_path / "gate-ran.txt"
    gate = tmp_path / "gate.py"
    gate.write_text(f"import pathlib\npathlib.Path({str(ran)!r}).write_text('ran')\n",
                    encoding="utf-8")
    on_any_machine = cli._cmd_unsafe_page
    monkeypatch.setattr(cli, "_cmd_unsafe_page",
                        lambda names, platform=None: on_any_machine(names, "win32"))

    rc = main(["merge", "--demo", "--scan", str(scan), "--repo", str(repo),
               "--cluster", "dupJ1", "--webroot", "webapp",
               "--jsp-compile-gate", f'"{sys.executable}" "{gate}"'])
    out = capsys.readouterr().out
    assert rc != 0, out
    assert out.splitlines()[-1] == (
        "refused: on Windows, cmd.exe would read the '&' in the page name "
        "/accounts/a&x.jsp as part of a command, so this merge stops before it "
        "changes a file or runs the compile gate"), out
    assert not ran.exists(), "the compile gate ran"
    assert (pages / "a&x.jsp").read_bytes() == PAGE_A
    assert (pages / "b.jsp").read_bytes() == PAGE_B
    assert not list((repo / "webapp").glob("WEB-INF/includes/*.jspf"))


def test_the_shared_fragment_is_never_handed_to_the_gate(tmp_path):
    """A .jspf is NOT standalone-compilable. Handing one to a JSP translator
    is a guaranteed parse error: the gate would fail on correct pages.
    """
    from ambitgraph.cli import _gate_page_args
    edits = [{"file": "webapp/accounts/a.jsp"},
             {"file": "webapp/WEB-INF/merged/ambit-shared-x.jspf"}]
    assert _gate_page_args(edits, "webapp") == ["/accounts/a.jsp"]


def test_pages_that_cannot_be_expressed_stop_the_gate_loudly(tmp_path,
                                                             capsys):
    """If the path arithmetic ever drops every
    page (an unexpected separator, a webroot mismatch), the gate would run
    over NOTHING and exit 0 — 'compile gate passed' over zero pages, a
    vacuous green of exactly the kind this stage exists to prevent. An
    empty page list must be a red, not a pass.
    """
    import json
    import sys
    from ambitgraph.cli import main
    repo = jsp_repo(tmp_path)
    scan = tmp_path / "scan"
    (scan / "results").mkdir(parents=True)
    (scan / "results" / "duplication.json").write_text(
        json.dumps({"clusters": [CL()], "unanchored": [], "too_short": [],
                    "stats": {}}), encoding="utf-8")
    gate = tmp_path / "gate.py"
    gate.write_text("import sys\nsys.exit(0)\n", encoding="utf-8")
    import ambitgraph.cli as cli
    real = cli._gate_page_args
    try:
        cli._gate_page_args = lambda edits, webroot: []
        rc = main(["merge", "--demo", "--scan", str(scan), "--repo",
                   str(repo), "--cluster", "dupJ1", "--webroot",
                   "webapp", "--jsp-compile-gate",
                   f'"{sys.executable}" "{gate}"'])
    finally:
        cli._gate_page_args = real
    out = capsys.readouterr().out
    assert rc != 0, out
    assert "no edited page" in out.lower(), out
    # and it RESTORED, like every other red in this sequence
    assert not list((repo / "webapp").glob("WEB-INF/includes/*.jspf"))


# ===========================================================================
# Comment blanking: _web_xml_groups strips XML comments before parsing
# declarations, so a commented-out group is never read as a live
# declaration, through the shared blank_comments("xml") helper, not an
# ad hoc `re.sub(r"<!--.*?-->", ...)` -- that regex needs a CLOSING `-->`
# to strip anything at all, so an UNTERMINATED comment's content would
# stay live. The helper blanks in place, and "an unterminated comment runs
# to EOF" (a real container's own behavior) comes for free.
# ===========================================================================

def test_web_xml_closed_comment_group_never_counts():
    raw = (b'<web-app><jsp-config>\n'
          b'<!-- <jsp-property-group><url-pattern>*.jspf</url-pattern>'
          b'</jsp-property-group> -->\n'
          b'</jsp-config></web-app>\n')
    assert _web_xml_groups(raw) == []


def test_web_xml_unterminated_comment_does_not_leak_a_fake_group():
    # the group below sits inside a comment that NEVER CLOSES -- to a real
    # container this is inert forever (everything after `<!--` with no
    # matching `-->` is comment, straight to EOF). An ad hoc regex
    # strips only a comment it can find the CLOSE of, so it would leave this
    # fake group visible to re.findall and report it as a real declaration
    # -- exactly backwards from the container's own behavior.
    raw = (
        b'<web-app>\n'
        b'  <!-- disabling this group for now\n'
        b'  <jsp-config>\n'
        b'    <jsp-property-group>\n'
        b'      <url-pattern>*.jspf</url-pattern>\n'
        b'      <page-encoding>UTF-8</page-encoding>\n'
        b'    </jsp-property-group>\n'
        b'  </jsp-config>\n'
        b'</web-app>\n'
    )
    assert _web_xml_groups(raw) == []


def test_web_xml_real_group_still_parses_pattern_and_encoding():
    raw = (b'<web-app><jsp-config>\n'
          b'<jsp-property-group>\n'
          b'<url-pattern>*.jspf</url-pattern>\n'
          b'<page-encoding>UTF-8</page-encoding>\n'
          b'</jsp-property-group>\n'
          b'</jsp-config></web-app>\n')
    assert _web_xml_groups(raw) == [(["*.jspf"], "UTF-8")]
