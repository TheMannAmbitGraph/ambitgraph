"""Consolidation residue reads as intended structure, not as new duplication.

When a JSP consolidation LANDS, the pages that used to hold the copied
block become pure wrappers of the one shared fragment — and the scanner
honestly re-clusters them at similarity 1.0 on every scan, forever.

Such a cluster carries `residue_of: "<fragment>"` — set ONLY when every
member is a pure wrapper — and `audit_findings` emits it with status
"residue" and severity 0. A bare "residue" chip beside real findings would
tell the wrong story: a success would look like a defect.

Three rules give it its words:
  * it says what it IS — "consolidation residue — intended structure";
  * it is NOT open work: it never enters the open count, the ruled count,
    or a severity rollup, and the burn-down names it separately;
  * the fragment path is DATA — verbatim, and linked to the landed merge
    record where one exists.
"""
import re

from ambitgraph.shell import audit_findings, build_shell

from test_shell import run_fixture, UNITS


def residue_cluster(cid="dup731", frag="/WEB-INF/merged/ambit-shared-dup586.jspf"):
    return {"id": cid, "size": 2, "medoid": "a/x.py::one",
            "mean_similarity": 1.0, "mean_drift": 0.0,
            "residue_of": frag,
            "members": [
                {"anchor": "a/x.py::one", "file": "a/x.py", "line": 3,
                 "drift": 0.0},
                {"anchor": "b/y.py::three", "file": "b/y.py", "line": 9,
                 "drift": 0.0}]}


def real_cluster(cid="dup001"):
    return {"id": cid, "size": 2, "medoid": "c/p.py::z",
            "mean_similarity": 0.9, "mean_drift": 0.1,
            "members": [
                {"anchor": "c/p.py::z", "file": "c/p.py", "line": 1,
                 "drift": 0.0},
                {"anchor": "d/q.py::z", "file": "d/q.py", "line": 2,
                 "drift": 0.2}]}


def run_with_residue(**kw):
    return run_fixture(
        "run-x",
        duplication={"clusters": [real_cluster(), residue_cluster()],
                     "unanchored": [], "too_short": [], "stats": {}},
        **kw)


def findings_block(html, slug="run-x"):
    return html.split(f'data-panel="audits.scans.findings.{slug}"')[1] \
               .split("</section>")[0]


# --- it says what it is ----------------------------------------------------

def test_residue_says_it_is_intended_structure():
    body = findings_block(build_shell([run_with_residue()], None, [], []))
    assert "consolidation residue — intended structure" in body


def test_residue_names_its_fragment_verbatim():
    frag = "/WEB-INF/merged/ambit-shared-dup586.jspf"
    body = findings_block(build_shell([run_with_residue()], None, [], []))
    assert frag in body
    # and it explains the shape rather than leaving a path to interpret
    assert "wrapper" in body.lower()


def test_a_hostile_fragment_path_is_data_not_markup():
    run = run_fixture("run-x", duplication={
        "clusters": [residue_cluster(frag='<img src=x onerror="x()">')],
        "unanchored": [], "too_short": [], "stats": {}})
    html = build_shell([run], None, [], [])
    assert '<img src=x' not in html
    assert "&lt;img src=x" in html


def test_residue_links_to_the_landed_merge_record_when_there_is_one():
    run = run_with_residue(merge_carry=[
        {"cluster_id": "dup586", "status": "landed", "from": "run-a",
         "member_anchors": ["a/x.py::one"]}])
    body = findings_block(build_shell([run], None, [], []))
    assert "dup586" in body
    assert "landed" in body


def test_residue_claims_no_link_when_no_record_matches():
    """The fragment naming convention is a convention, not a guarantee —
    an unmatched residue says what it is and claims nothing more."""
    run = run_with_residue(merge_carry=[
        {"cluster_id": "dup777", "status": "landed", "from": "run-a",
         "member_anchors": ["z::z"]}])
    body = findings_block(build_shell([run], None, [], []))
    assert "consolidation residue" in body
    assert "dup777" not in body


# --- it is not open work ---------------------------------------------------

def test_residue_never_counts_as_an_open_finding():
    run = run_with_residue()
    body = findings_block(build_shell([run], None, [], []))
    line = re.search(r'<div class="burnline">(.*?)</div>', body, re.S).group(1)
    # one real finding open; the residue is named on its own, never folded
    assert "1 finding open" in line
    assert "1 consolidation residue" in line


def test_residue_carries_no_severity_and_says_so():
    run = run_with_residue()
    body = findings_block(build_shell([run], None, [], []))
    card = body.split('data-finding="dup731"')[1].split("</div></div>")[0]
    assert "severity" not in card.lower()


def test_the_findings_total_still_re_sums_with_residue_present():
    """The lead is the findings total and its parts must sum, the residue
    among them."""
    run = run_with_residue()
    body = findings_block(build_shell([run], None, [], []))
    line = re.search(r'<div class="burnline">(.*?)</div>', body, re.S).group(1)
    total = int(re.search(r"<b>(\d+) findings?</b>", line).group(1))
    parts = sum(int(n) for n in re.findall(
        r"(\d+) (?:findings? open|ruled or partially ruled|"
        r"consolidation residue)", line))
    assert parts == total, line


def test_residue_sorts_below_real_findings():
    """Severity order runs the list; a zero-severity success story must
    never sit above a real duplication finding."""
    fs = audit_findings(run_with_residue())
    assert [f["status"] for f in fs][-1] == "residue"


def test_a_run_without_residue_says_nothing_about_it():
    run = run_fixture("run-x", duplication={
        "clusters": [real_cluster()], "unanchored": [], "too_short": [],
        "stats": {}})
    body = findings_block(build_shell([run], None, [], []))
    assert "residue" not in body


def test_residue_is_not_starved_by_the_severity_cap():
    """A residue cluster is severity 0 and the findings list caps at the
    30 HIGHEST-severity, so under a shared cap the one success story on
    the page would be the first row cut — named in the burn-down and then
    nowhere to be found. Residue is excluded from the severity population
    and rendered on its own, under its own (small) cap."""
    from ambitgraph.shell import _FINDINGS_CAP
    clusters = [dict(real_cluster(f"dup{i:03d}"),
                     members=[{"anchor": f"f{i}/a.py::z", "file": f"f{i}/a.py",
                               "line": 1, "drift": 0.0},
                              {"anchor": f"f{i}/b.py::z", "file": f"f{i}/b.py",
                               "line": 2, "drift": 0.2}])
                for i in range(_FINDINGS_CAP + 5)]
    clusters.append(residue_cluster())
    run = run_fixture("run-x", duplication={
        "clusters": clusters, "unanchored": [], "too_short": [],
        "stats": {}})
    body = findings_block(build_shell([run], None, [], []))
    assert 'data-finding="dup731"' in body
    # and the severity cap note counts only what it actually caps
    assert f"{_FINDINGS_CAP} highest-severity of {_FINDINGS_CAP + 5}" in body


def test_many_residues_cap_in_the_same_idiom():
    from ambitgraph.shell import _RESIDUE_CAP
    clusters = [residue_cluster(f"dup{200 + i}") for i in range(_RESIDUE_CAP + 3)]
    run = run_fixture("run-x", duplication={
        "clusters": clusters, "unanchored": [], "too_short": [],
        "stats": {}})
    body = findings_block(build_shell([run], None, [], []))
    assert body.count('class="finding"') == _RESIDUE_CAP
    assert f"{_RESIDUE_CAP} of {_RESIDUE_CAP + 3} consolidation residue" in body


def test_residue_offers_no_consolidation_plan():
    """A residue card offers no 4-step plan for consolidating it: `ambit
    merge` refuses a residue cluster in plain words ("merging them would
    wrap a wrapper"), and a screen must not walk a human toward a command
    that will refuse them."""
    body = findings_block(build_shell([run_with_residue()], None, [], []))
    card = body.split('data-finding="dup731"')[1]
    card = card.split('data-finding=')[0]
    assert "safety-fold" not in card
    # the REAL finding on the same screen still carries its plan
    real = body.split('data-finding="dup001"')[1].split('data-finding=')[0]
    assert "safety-fold" in real


def test_prose_never_breaks_mid_word():
    """`.finding .ev` holds a SENTENCE as well as file paths, and
    `word-break:break-all` would split its words ("Not / hing to merge").
    Prose containers wrap at word boundaries and break only a word that
    cannot fit at all; break-all stays where it belongs — on <code> and
    .mono."""
    html = build_shell([run_with_residue()], None, [], [])
    css = html.split("<style>")[1].split("</style>")[0]
    for sel in (".finding .ev", ".disclosure .ev"):
        rule = css.split(sel)[1].split("}")[0].replace(" ", "")
        assert "word-break:break-all" not in rule, sel
        assert "overflow-wrap:anywhere" in rule, sel
