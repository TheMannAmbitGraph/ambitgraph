"""A counted noun in the engine's own sentences reads in the singular at one.

Every sentence here is produced by the product function that returns the
finished text (a refusal reason, a report line, a blind-spot sentence, an
emitted workflow script run under node), and asserted at a count of exactly
one and, where the sentence was already right, at the counts around it:
zero and two or more keep the plural, byte for byte.
"""
import ast
import json
import subprocess

import pytest

from ambitgraph import codelib, edges, merge, merge_jsp, objects, parameterize as pz
from ambitgraph import symbols as sym
from ambitgraph.emit import (emit_characterize, emit_cluster, emit_explain,
                             emit_extract, emit_ownership, emit_roles,
                             emit_suggest, emit_vocab)
from ambitgraph.gate_check import format_findings
from ambitgraph.inventory import build_inventory
from ambitgraph.config import ScanConfig
from ambitgraph.merge import (build_merge_report, class_characterization_wall,
                              plan_merge, record_landed)
from ambitgraph.merge_jsp import expansion_equivalent, plan_merge_jsp
from jsexec import NODE
from test_merge import CLUSTER as MERGE_CLUSTER, HELPER_A, HELPER_B
from test_merge_jsp import BLOCK, CL as JSP_CLUSTER, cluster as jsp_cluster, jsp_repo
from test_parameterized_wall import param_cluster, param_repo
from test_record_landed import BUILT, RECEIPT, _map


# ------------------------------------------------------------------ codelib

def test_codelib_names_two_colliding_ids_in_the_plural():
    payload = {"units": [{"id": "a"}, {"id": "a"}, {"id": "b"}, {"id": "b"}]}
    with pytest.raises(codelib.ExportError) as seen:
        codelib.reconcile_totals(payload)
    assert "2 colliding unit ids after webroot stripping" in str(seen.value)
    with pytest.raises(codelib.ExportError) as seen:
        codelib.reconcile_totals(payload, source_ids_by_export_id={"a": ["x"], "b": ["y"]})
    assert "2 colliding unit ids after webroot stripping" in str(seen.value)


def test_codelib_names_one_colliding_id_in_the_singular():
    payload = {"units": [{"id": "a"}, {"id": "a"}]}
    with pytest.raises(codelib.ExportError) as seen:
        codelib.reconcile_totals(payload)
    assert "1 colliding unit id after webroot stripping" in str(seen.value)
    with pytest.raises(codelib.ExportError) as seen:
        codelib.reconcile_totals(payload, source_ids_by_export_id={"a": ["x", "y"]})
    assert "1 colliding unit id after webroot stripping" in str(seen.value)


# -------------------------------------------------------------------- edges

def _ruby_sentence(coverage):
    return " ".join(edges.rb_call_blind_sentences(coverage))


@pytest.mark.parametrize("count, tail", [
    (1, "at least 1 such call site was found on this scan."),
    (2, "at least 2 such call sites were found on this scan."),
    (243, "at least 243 such call sites were found on this scan."),
], ids=["one", "two", "many"])
def test_ruby_lower_bound_agrees_with_its_count(count, tail):
    assert tail in _ruby_sentence({edges.RB_CALL_BARE_LOWER_BOUND: count})


@pytest.mark.parametrize("distinct, ambiguous, tail", [
    (1, 1, "of 1 distinct callable name this scan found, 1 (100 percent) is defined more "
           "than once and so draws no call edge under any name they share."),
    (5, 1, "of 5 distinct callable names this scan found, 1 (20 percent) is defined more "
           "than once and so draws no call edge under any name they share."),
    (462, 66, "of 462 distinct callable names this scan found, 66 (14 percent) are defined "
              "more than once and so draw no call edge under any name they share."),
    (2, 2, "of 2 distinct callable names this scan found, 2 (100 percent) are defined "
           "more than once and so draw no call edge under any name they share."),
], ids=["one of one", "one of five", "many", "two of two"])
def test_ruby_ambiguous_share_agrees_with_both_counts(distinct, ambiguous, tail):
    text = _ruby_sentence({edges.RB_CALL_DEFINER_POOL_DISTINCT: distinct,
                           edges.RB_CALL_DEFINER_POOL_AMBIGUOUS: ambiguous})
    assert tail in text


# ------------------------------------------------------------------ symbols

@pytest.mark.parametrize("marker, unstated, tail", [
    (1, 1, "This scan saw 1 such marker, but 1 method falls under it (a private, "),
    (1, 2, "This scan saw 1 such marker, but 2 methods fall under it (a private, "),
    (29, 100, "This scan saw 29 such markers, but 100 methods fall under one of them "),
    (0, 2, "This scan saw 0 such markers, but 2 methods fall under one of them "),
    (2, 0, "This scan saw 2 such markers, but 0 methods fall under one of them "),
], ids=["one and one", "one and two", "many", "none and two", "two and none"])
def test_ruby_visibility_sentence_agrees_with_both_counts(marker, unstated, tail):
    out = sym.rb_symbol_blind_sentences({
        "rb_visibility_marker_held": marker,
        sym.RB_VISIBILITY_UNSTATED_METHODS: unstated})
    assert tail in out[0]


def test_ruby_visibility_sentence_verbs_follow_the_unstated_count():
    one = sym.rb_symbol_blind_sentences({
        "rb_visibility_marker_held": 3, sym.RB_VISIBILITY_UNSTATED_METHODS: 1})[0]
    many = sym.rb_symbol_blind_sentences({
        "rb_visibility_marker_held": 3, sym.RB_VISIBILITY_UNSTATED_METHODS: 4})[0]
    assert "and so reports an empty visibility" in one
    assert "and so report an empty visibility" in many


# ------------------------------------------------------------------ objects

@pytest.fixture
def one_file_repo(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "m.py").write_text("def f():\n    return {'a': 1, 'b': 2}\n",
                               encoding="utf-8", newline="\n")
    return root


def _admission(root, monkeypatch, keys, read_keys):
    monkeypatch.setattr(objects, "RECORD_MIN_KEYS", keys)
    monkeypatch.setattr(objects, "RECORD_KEYS_FOR_A_READ", read_keys)
    cfg = ScanConfig()
    artifact = objects.build_object_schema_artifact(
        root, build_inventory(root, cfg)["manifest"], cfg,
        generated_at="2026-01-01T00:00:00Z")
    return artifact["record_admission"]


@pytest.mark.parametrize("keys, read_keys, rule, read", [
    (2, 2, "with at least 2 keys, admitted", "read at least 2 distinct keys of the shape"),
    (1, 1, "with at least 1 key, admitted", "read at least 1 distinct key of the shape"),
    (3, 4, "with at least 3 keys, admitted", "read at least 4 distinct keys of the shape"),
], ids=["shipped two", "one", "three and four"])
def test_the_record_admission_rule_agrees_with_its_thresholds(
        one_file_repo, monkeypatch, keys, read_keys, rule, read):
    admission = _admission(one_file_repo, monkeypatch, keys, read_keys)
    assert rule in admission["rule"]
    assert read in admission["read_at"]


# -------------------------------------------------------------------- merge

def _wall(code):
    return class_characterization_wall(ast.parse(code).body[0])


@pytest.mark.parametrize("code, tail", [
    ("@one\nclass A:\n    pass\n", "wrapped by decorator `one`, which v0 cannot execute"),
    ("@one\n@two\nclass A:\n    pass\n",
     "wrapped by decorators `one`, `two`, which v0 cannot execute"),
    ("class A(metaclass=M):\n    pass\n", "declares class keyword (metaclass) —"),
    ("class A(metaclass=M, flag=1):\n    pass\n",
     "declares class keywords (metaclass, flag) —"),
    ("class A:\n    @one\n    def m(self):\n        pass\n",
     "method `m` is wrapped by decorator `one`, which v0 cannot execute"),
    ("class A:\n    @one\n    @two\n    def m(self):\n        pass\n",
     "method `m` is wrapped by decorators `one`, `two`, which v0 cannot execute"),
], ids=["class decorator one", "class decorators two", "keyword one", "keywords two",
        "method decorator one", "method decorators two"])
def test_the_class_wall_names_its_decorators_and_keywords_by_count(code, tail):
    assert tail in _wall(code)


def _plan_across(tmp_path, dirs):
    repo = tmp_path / "repo"
    members = []
    for index, folder in enumerate(dirs):
        (repo / folder).mkdir(parents=True)
        (repo / folder / "m.py").write_text(
            HELPER_A if index == 0 else HELPER_B, encoding="utf-8")
        members.append({"anchor": "%s/m.py::%s" % (folder, "round2" if index == 0 else "r2"),
                        "file": "%s/m.py" % folder, "line": 3 if index == 0 else 5,
                        "drift": 0.0})
    cluster = {"id": "dupX", "size": 2, "medoid": members[0]["anchor"],
               "mean_similarity": 1.0, "mean_drift": 0.0, "members": members}
    return plan_merge(cluster, repo)


def test_a_path_segment_that_is_no_identifier_is_named_in_the_singular(tmp_path):
    plan = _plan_across(tmp_path, ["WEB-INF", "other"])
    assert not plan["ok"]
    assert "path segment ['WEB-INF'] is not an identifier and the copies span" in plan["reason"]


def test_two_path_segments_that_are_no_identifier_are_named_in_the_plural(tmp_path):
    repo = tmp_path / "repo"
    folders = ["WEB-INF/a-b", "other"]
    members = []
    for index, folder in enumerate(folders):
        (repo / folder).mkdir(parents=True)
        (repo / folder / "m.py").write_text(HELPER_A if index == 0 else HELPER_B,
                                            encoding="utf-8")
        members.append({"anchor": "%s/m.py::%s" % (folder, "round2" if index == 0 else "r2"),
                        "file": "%s/m.py" % folder, "line": 3 if index == 0 else 5,
                        "drift": 0.0})
    plan = plan_merge({"id": "dupX", "size": 2, "medoid": members[0]["anchor"],
                       "mean_similarity": 1.0, "mean_drift": 0.0, "members": members}, repo)
    assert not plan["ok"]
    assert "path segments ['WEB-INF', 'a-b'] are not identifiers and the copies span" in plan["reason"]


def _plan_hoist_importing(tmp_path, imports):
    """Plan a function cluster copied into pkg_a and pkg_b whose body calls
    one helper per (package, helper) pair, each imported from its package,
    so the shared module would import back into every package named."""
    repo = tmp_path / "repo"
    for package in ("pkg_a", "pkg_b"):
        (repo / package).mkdir(parents=True)
    for package, helper in imports:
        (repo / package / ("%s.py" % helper)).write_text(
            "def %s():\n    return 1\n" % helper, encoding="utf-8")
    head = "".join("from %s.%s import %s\n" % (package, helper, helper)
                   for package, helper in imports)
    calls = " + ".join("%s()" % helper for _, helper in imports)
    body = head + "\n\ndef go():\n    return %s + 1\n" % calls
    line = body.split("\n").index("def go():") + 1
    for package in ("pkg_a", "pkg_b"):
        (repo / package / "mod.py").write_text(body, encoding="utf-8")
    members = [{"anchor": "%s/mod.py::go" % package, "file": "%s/mod.py" % package,
                "line": line, "kind": "function"} for package in ("pkg_a", "pkg_b")]
    return plan_merge({"id": "dupCycle", "size": 2, "medoid": members[0]["anchor"],
                       "members": members}, repo)


def test_a_hoist_importing_back_into_one_member_package_names_it_in_the_singular(tmp_path):
    plan = _plan_hoist_importing(tmp_path, [("pkg_b", "helper")])
    assert not plan["ok"]
    assert ("shared module import back into member package ['pkg_b'] while every "
            "member imports the shared module") in plan["reason"]


def test_a_hoist_importing_back_into_two_member_packages_names_them_in_the_plural(tmp_path):
    plan = _plan_hoist_importing(tmp_path, [("pkg_a", "first"), ("pkg_b", "second")])
    assert not plan["ok"]
    assert ("shared module import back into member packages ['pkg_a', 'pkg_b'] while "
            "every member imports the shared module") in plan["reason"]


@pytest.mark.parametrize("fields, tail", [
    ({"deployed_tip": ""}, "missing required field for the landed receipt: deployed_tip — refusing"),
    ({"deployed_tip": "", "verified_by": ""},
     "missing required fields for the landed receipt: deployed_tip, verified_by — refusing"),
], ids=["one field", "two fields"])
def test_record_landed_names_its_missing_fields_by_count(fields, tail):
    given = dict(RECEIPT, **fields)
    out = record_landed(_map(BUILT), "dup134", **given)
    assert not out["ok"]
    assert tail in out["reason"]


def _report_text(size):
    cluster = {"id": "dup001", "size": size, "mean_similarity": 1.0}
    plan = {"shared_module": "pkg.shared", "members": [{"file": "pkg/a.py", "name": "fn"}]}
    return build_merge_report(cluster, plan, {"agreement": "x"}, [], "", True)


@pytest.mark.parametrize("size, head", [
    (1, '<p class="sub">1 copy · similarity'),
    (0, '<p class="sub">0 copies · similarity'),
    (2, '<p class="sub">2 copies · similarity'),
], ids=["one", "zero", "two"])
def test_the_merge_report_counts_its_copies(size, head):
    assert head in _report_text(size)


def test_the_hostile_text_of_a_cluster_size_still_reads_as_text():
    assert '<p class="sub">1; drop copies · similarity' in _report_text("1; drop")


@pytest.mark.parametrize("copies, scenarios, text", [
    (1, 1, "1 copy agrees on 1 stub scenario"),
    (2, 1, "2 copies agree on 1 stub scenario"),
    (4, 3, "4 copies agree on 1 stub scenario (reconfirmed 3x)"),
    (0, 1, "0 copies agree on 1 stub scenario"),
], ids=["one", "two", "four", "zero"])
def test_the_scenario_agreement_counts_its_copies(copies, scenarios, text):
    assert merge._scenario_agreement(copies, scenarios) == text


@pytest.mark.parametrize("copies, inputs, text", [
    (2, 3, "2 copies agree on 3 sampled inputs"),
    (2, 1, "2 copies agree on 1 sampled input"),
], ids=["three inputs", "one input"])
def test_record_outputs_counts_its_sampled_inputs(tmp_path, copies, inputs, text):
    repo = tmp_path / "repo"
    (repo / "pkg").mkdir(parents=True)
    (repo / "pkg" / "a.py").write_text(HELPER_A, encoding="utf-8")
    (repo / "pkg" / "b.py").write_text(HELPER_B, encoding="utf-8")
    plan = plan_merge(MERGE_CLUSTER, repo)
    rec = merge.record_outputs(plan, repo, [[1.234]] * inputs)
    assert rec["ok"], rec
    assert rec["agreement"] == text


# ---------------------------------------------------------------- merge_jsp

def _one_line_member_repo(tmp_path):
    root = jsp_repo(tmp_path)
    (root / "webapp" / "accounts" / "one.jsp").write_bytes(b"<p>x</p>\n")
    return root


def test_an_anchor_beyond_a_one_line_file_names_its_line_count_in_the_singular(tmp_path):
    root = _one_line_member_repo(tmp_path)
    plan = plan_merge_jsp(
        jsp_cluster([("webapp/accounts/one.jsp", 5), ("webapp/accounts/a.jsp", 3)]),
        root, webroot="webapp")
    assert not plan["ok"]
    assert "out of range for webapp/accounts/one.jsp (1 line)" in plan["reason"]


def test_an_anchor_beyond_a_longer_file_keeps_the_plural(tmp_path):
    root = jsp_repo(tmp_path)
    plan = plan_merge_jsp(
        jsp_cluster([("webapp/accounts/a.jsp", 99), ("webapp/accounts/b.jsp", 4)]),
        root, webroot="webapp")
    assert not plan["ok"]
    assert "out of range for webapp/accounts/a.jsp (8 lines)" in plan["reason"]


def test_a_window_of_one_line_names_its_size_in_the_singular(tmp_path):
    root = tmp_path / "repo"
    (root / "webapp").mkdir(parents=True)
    (root / "webapp" / "a.jsp").write_bytes(b"<%-- A --%>\n<p>same</p>\n<div>a</div>\n")
    (root / "webapp" / "b.jsp").write_bytes(b"<%-- B --%>\n<p>same</p>\n<span>b</span>\n")
    plan = plan_merge_jsp(jsp_cluster([("webapp/a.jsp", 2), ("webapp/b.jsp", 2)]),
                          root, webroot="webapp")
    assert not plan["ok"]
    assert "is too small (1 line, minimum 3)" in plan["reason"]


def test_a_window_of_two_lines_keeps_the_plural(tmp_path):
    root = tmp_path / "repo"
    (root / "webapp").mkdir(parents=True)
    (root / "webapp" / "a.jsp").write_bytes(b"<%-- A --%>\n<p>same</p>\n<p>same2</p>\n<div>a</div>\n")
    (root / "webapp" / "b.jsp").write_bytes(b"<%-- B --%>\n<p>same</p>\n<p>same2</p>\n<span>b</span>\n")
    plan = plan_merge_jsp(jsp_cluster([("webapp/a.jsp", 2), ("webapp/b.jsp", 2)]),
                          root, webroot="webapp")
    assert not plan["ok"]
    assert "is too small (2 lines, minimum 3)" in plan["reason"]


def test_one_member_outside_the_webroot_is_named_in_the_singular(tmp_path):
    root = jsp_repo(tmp_path)
    plan = plan_merge_jsp(
        jsp_cluster([("webapp/accounts/a.jsp", 3), ("elsewhere/c.jsp", 4)]),
        root, webroot="webapp")
    assert not plan["ok"]
    assert plan["reason"] == ("member outside the declared webroot 'webapp': "
                              "['elsewhere/c.jsp']")


def test_two_members_outside_the_webroot_are_named_in_the_plural(tmp_path):
    root = jsp_repo(tmp_path)
    plan = plan_merge_jsp(JSP_CLUSTER(), root, webroot="othersite")
    assert not plan["ok"]
    assert plan["reason"].startswith("members outside the declared webroot 'othersite': ")


def test_the_expansion_proof_counts_files_and_lines(tmp_path):
    root = tmp_path / "repo"
    (root / "webapp").mkdir(parents=True)
    page = (b"<%-- top --%>\n" + BLOCK
            + b"<div>middle, long enough to separate</div>\n" + BLOCK
            + b"<div>bottom</div>\n")
    (root / "webapp" / "twice.jsp").write_bytes(page)
    plan = plan_merge_jsp(
        jsp_cluster([("webapp/twice.jsp", 2), ("webapp/twice.jsp", 8)], cid="dupJ2"),
        root, webroot="webapp")
    assert plan["ok"], plan.get("reason")
    merge_jsp.apply_merge_jsp(plan, root)
    ok, evidence = expansion_equivalent(plan, root, {"webapp/twice.jsp": page})
    assert ok, evidence
    assert evidence.startswith("1/1 file byte-identical after expansion · fragment 5 lines sha1 ")


def test_the_expansion_proof_keeps_the_plural_for_two_files(tmp_path):
    root = jsp_repo(tmp_path)
    originals = {f: (root / f).read_bytes()
                 for f in ("webapp/accounts/a.jsp", "webapp/accounts/b.jsp")}
    plan = plan_merge_jsp(JSP_CLUSTER(), root, webroot="webapp")
    merge_jsp.apply_merge_jsp(plan, root)
    ok, evidence = expansion_equivalent(plan, root, originals)
    assert ok, evidence
    assert evidence.startswith("2/2 files byte-identical after expansion · fragment 5 lines sha1 ")


# ------------------------------------------------------------- parameterize

def _proposal(tmp_path):
    out = pz.plan_parameterized_merge(param_cluster(), param_repo(tmp_path))
    assert out["ok"], out.get("reason")
    return out


def test_a_cluster_of_one_unit_is_refused_as_one_unit_describing_one_site(tmp_path):
    cluster = param_cluster()
    cluster["members"] = cluster["members"][:1]
    out = pz.plan_parameterized_merge(cluster, param_repo(tmp_path))
    assert not out["ok"]
    assert "(1 unit describing one code site)" in out["reason"]


def test_a_cluster_of_two_units_at_one_site_keeps_the_plural(tmp_path):
    cluster = param_cluster()
    cluster["members"][1] = dict(cluster["members"][0])
    out = pz.plan_parameterized_merge(cluster, param_repo(tmp_path))
    assert not out["ok"]
    assert "(2 units describing one code site)" in out["reason"]


def test_the_shared_unit_docstring_counts_its_ratified_parameters(tmp_path):
    shared = _proposal(tmp_path)["shared_code"]
    assert "1 ratified parameter: `demo_switch`. Each site keeps" in shared


@pytest.mark.parametrize("parameters, sites, head", [
    (1, 2, "Proposed: one shared implementation with 1 parameter, across 2 sites. Awaiting"),
    (2, 2, "Proposed: one shared implementation with 2 parameters, across 2 sites. Awaiting"),
    (0, 2, "Proposed: one shared implementation with 0 parameters, across 2 sites. Awaiting"),
    (1, 1, "Proposed: one shared implementation with 1 parameter, across 1 site. Awaiting"),
    (1, 0, "Proposed: one shared implementation with 1 parameter, across 0 sites. Awaiting"),
], ids=["one parameter", "two parameters", "no parameter", "one site", "no site"])
def test_the_plain_words_count_parameters_and_sites(tmp_path, parameters, sites, head):
    proposal = _proposal(tmp_path)
    shaped = dict(proposal,
                  parameters=(proposal["parameters"] * 2)[:parameters],
                  members=proposal["members"][:sites])
    assert pz._plain_words(shaped).startswith(head)


def _iteration_log(n):
    return [{"kind": "iterate", "path": "coordinator.items", "args": [n]}]


@pytest.mark.parametrize("n, head", [
    (1, "iterating 'coordinator.items' manufactured 1 sentinel element but"),
    (2, "iterating 'coordinator.items' manufactured 2 sentinel elements but"),
    (7, "iterating 'coordinator.items' manufactured 7 sentinel elements but"),
], ids=["one", "two", "seven"])
def test_the_iteration_gap_counts_its_sentinel_elements(n, head):
    assert head in pz._iteration_coverage_gap(_iteration_log(n))


@pytest.mark.parametrize("n, words", [
    (1, "at N=1 sentinel element: "),
    (2, "at N=2 sentinel elements: "),
    (7, "at N=7 sentinel elements: "),
], ids=["one", "two", "seven"])
def test_the_vacuous_pin_refusal_counts_its_sentinel_elements(tmp_path, monkeypatch, n, words):
    proposal = _proposal(tmp_path)
    monkeypatch.setattr(pz, "_DUAL_ITER_N", (n,))
    monkeypatch.setattr(pz, "run_module_stub",
                        lambda code, name, iter_n: {"vacuous": "no call reached a stub"})
    out = pz.record_parameterized_outputs(proposal, tmp_path / "repo")
    assert not out["ok"]
    assert "could not be characterized at all (" + words in out["reason"]
    assert " — no call reached a stub) — every site" in out["reason"]


def test_the_pin_evidence_counts_sites_and_element_counts(tmp_path):
    proposal = _proposal(tmp_path)
    repo = tmp_path / "repo"
    out = pz.record_parameterized_outputs(proposal, repo)
    assert out["ok"], out.get("reason")
    assert out["evidence"].startswith("2 sites pinned individually at 2 element counts each")
    first = proposal["members"][0]
    one_site = dict(proposal, members=[first], parameters=[
        dict(proposal["parameters"][0],
             bindings=[b for b in proposal["parameters"][0]["bindings"]
                       if b["anchor"] == first["anchor"]])])
    out = pz.record_parameterized_outputs(one_site, repo)
    assert out["ok"], out.get("reason")
    assert out["evidence"].startswith("1 site pinned individually at 2 element counts each")


@pytest.mark.parametrize("pinned, text", [
    (1, "— behaves as it did: 1 pinned call, green before the change"),
    (2, "— behaves as it did: 2 pinned calls, green before the change"),
    (0, "— behaves as it did: 0 pinned calls, green before the change"),
], ids=["one", "two", "none"])
def test_the_parameterized_report_counts_the_pinned_calls(tmp_path, pinned, text):
    proposal = _proposal(tmp_path)
    key = pz.site_key(proposal["members"][0]["file"], proposal["members"][0]["name"])
    plan = dict(proposal, proposal_sha256="0" * 64)
    html = pz.build_parameterized_report(
        param_cluster(), plan, {"proof_counts": {key: pinned}}, [], "", {"decided_by": "A. Reader"})
    assert text in html


@pytest.mark.parametrize("parameters, sites, head", [
    (1, 2, '<p class="sub">2 sites · one shared implementation with 1 parameter · '),
    (2, 2, '<p class="sub">2 sites · one shared implementation with 2 parameters · '),
    (1, 1, '<p class="sub">1 site · one shared implementation with 1 parameter · '),
], ids=["one parameter", "two parameters", "one site"])
def test_the_parameterized_report_counts_sites_and_parameters(tmp_path, parameters, sites, head):
    proposal = _proposal(tmp_path)
    plan = dict(proposal, proposal_sha256="0" * 64,
                parameters=(proposal["parameters"] * 2)[:parameters],
                members=proposal["members"][:sites])
    html = pz.build_parameterized_report(
        param_cluster(), plan, {"proof_counts": {}}, [], "", {"decided_by": "A. Reader"})
    assert head in html


# --------------------------------------------------------------- gate_check

def _result(**fields):
    base = {"ok": False, "base": "HEAD", "findings": [], "unresolved_units": [],
            "low_confidence_units": [], "unchecked_files": [], "exempt_files": [],
            "file_coverage": {}, "unparsed_disclosures": []}
    base.update(fields)
    return base


def _units(n):
    return ["app/u%d.py::f" % i for i in range(n)]


def _files(n, reason="unreadable"):
    return [{"file": "app/f%d.py" % i, "reason": reason} for i in range(n)]


@pytest.mark.parametrize("n, head", [
    (1, "WARNING: 1 mapped unit could not be fingerprinted at the base (map may be stale"),
    (2, "WARNING: 2 mapped units could not be fingerprinted at the base (map may be stale"),
], ids=["one", "two"])
def test_the_report_counts_unresolved_units(n, head):
    assert head in format_findings(_result(unresolved_units=_units(n)))


@pytest.mark.parametrize("n, head", [
    (1, "WARNING: 1 mapped .py unit resolved only by substring, not AST-verified — "
        "its fingerprint sits at a guessed line (re-scan the map): "),
    (2, "WARNING: 2 mapped .py units resolved only by substring, not AST-verified — "
        "their fingerprints sit at a guessed line (re-scan the map): "),
], ids=["one", "two"])
def test_the_report_counts_low_confidence_units(n, head):
    assert head in format_findings(_result(low_confidence_units=_units(n)))


@pytest.mark.parametrize("n, head", [
    (1, "WARNING: 1 line of disclosures.jsonl could not be read as a record (line 1 not JSON)"),
    (2, "WARNING: 2 lines of disclosures.jsonl could not be read as a record "
        "(line 1 not JSON, line 2 not JSON)"),
], ids=["one", "two"])
def test_the_report_counts_unparsed_disclosure_lines(n, head):
    rows = [{"line": i + 1, "reason": "not_json"} for i in range(n)]
    assert head in format_findings(_result(unparsed_disclosures=rows))


@pytest.mark.parametrize("n, head", [
    (1, "UNCHECKED: 1 changed file the check did not read ("),
    (2, "UNCHECKED: 2 changed files the check did not read ("),
], ids=["one", "two"])
def test_the_report_counts_unchecked_files(n, head):
    assert head in format_findings(_result(unchecked_files=_files(n)))


@pytest.mark.parametrize("n, head", [
    (1, "EXEMPT: 1 changed file the check owes no reading ("),
    (2, "EXEMPT: 2 changed files the check owes no reading ("),
], ids=["one", "two"])
def test_the_report_counts_exempt_files(n, head):
    assert head in format_findings(_result(exempt_files=_files(n)))


@pytest.mark.parametrize("units, files, last", [
    (1, 1, "gate check: INCOMPLETE — mapped unit and changed file named above could not be "
           "verified; re-scan the map and make the file readable before treating this change "
           "as clean"),
    (2, 3, "gate check: INCOMPLETE — mapped units and changed files named above could not be "
           "verified; re-scan the map and make the files readable before treating this change "
           "as clean"),
    (2, 1, "gate check: INCOMPLETE — mapped units and changed file named above could not be "
           "verified; re-scan the map and make the file readable before treating this change "
           "as clean"),
], ids=["one and one", "two and three", "two and one"])
def test_the_closing_line_counts_units_and_files_together(units, files, last):
    report = format_findings(_result(unresolved_units=_units(units),
                                     unchecked_files=_files(files)))
    assert report.splitlines()[-1] == last


@pytest.mark.parametrize("files, last", [
    (1, "gate check: INCOMPLETE — changed file named above was not read; this change is not "
        "verified clean until it is"),
    (2, "gate check: INCOMPLETE — changed files named above were not read; this change is not "
        "verified clean until they are"),
], ids=["one", "two"])
def test_the_closing_line_counts_unread_files(files, last):
    report = format_findings(_result(unchecked_files=_files(files)))
    assert report.splitlines()[-1] == last


@pytest.mark.parametrize("units, last", [
    (1, "gate check: INCOMPLETE — mapped unit named above could not be verified at the base; "
        "re-scan the map before treating this change as clean"),
    (2, "gate check: INCOMPLETE — mapped units named above could not be verified at the base; "
        "re-scan the map before treating this change as clean"),
], ids=["one", "two"])
def test_the_closing_line_counts_unverified_units(units, last):
    report = format_findings(_result(low_confidence_units=_units(units)))
    assert report.splitlines()[-1] == last


def test_a_finding_line_names_where_it_is_without_a_counted_noun():
    finding = {"file": "app/a.py", "lines": "3-9", "regenerates": "app/b.py::f",
               "similarity": 0.9, "disclosed": False, "covered_by": "", "aggravation": ""}
    first = format_findings(_result(findings=[finding])).splitlines()[0]
    assert first == "[UNDISCLOSED] app/a.py:3-9 regenerates app/b.py::f (similarity 0.9)"


# --------------------------------------------------------------------- emit

LOG_DRIVER = """const fs = require('fs')
const body = fs.readFileSync(process.argv[2], 'utf8').split('\\n').slice(1).join('\\n')
const answer = JSON.parse(process.argv[3])
const logs = []
const Run = Object.getPrototypeOf(async function () {}).constructor
new Run('phase', 'log', 'agent', 'parallel', 'budget', body)(
  () => {}, m => logs.push(m), async () => answer,
  fns => Promise.all(fns.map(f => f())), { spent: () => 0 })
  .then(() => console.log(JSON.stringify(logs)))
"""

AGENT_ANSWER = {"units": [{"file": "src/app.py"}], "files_read": ["src/app.py"],
                "assignments": [{}], "assessments": [{}], "inputs": [[1]],
                "answers": [{}], "members": [{}], "groups": [],
                "families": [{"name": "f", "members": ["a"]}]}

needs_node = pytest.mark.skipif(NODE is None, reason="node is not installed")


def _logged(tmp_path, script, answer=None):
    """The lines the emitted workflow script logs when every agent returns `answer`."""
    script_file = tmp_path / "workflow.js"
    script_file.write_bytes(script.encode("utf-8"))
    driver = tmp_path / "driver.js"
    driver.write_bytes(LOG_DRIVER.encode("utf-8"))
    run = subprocess.run([NODE, str(driver), str(script_file), json.dumps(answer or AGENT_ANSWER)],
                         capture_output=True, text=True, timeout=60)
    assert run.returncode == 0, run.stderr
    return json.loads(run.stdout)


@pytest.fixture
def engine_cfg(cfg_vocab):
    cfg_vocab.areas = {"platform": "core plumbing", "product": "user features"}
    return cfg_vocab


def _batches(n):
    return [["src/app.py"] for _ in range(n)]


@needs_node
@pytest.mark.parametrize("batches, line", [
    (1, "wave1: 1/1 batch ok; uncovered: 0/1"),
    (2, "wave1: 2/2 batches ok; uncovered: 0/2"),
], ids=["one", "two"])
def test_the_extract_script_counts_its_batches(tmp_path, engine_cfg, batches, line):
    script = emit_extract(engine_cfg, "C:/fake/repo", _batches(batches))
    assert line in _logged(tmp_path, script)


@needs_node
@pytest.mark.parametrize("units, line", [
    (1, "cluster: 1/1 shard ok"),
], ids=["one"])
def test_the_cluster_script_counts_its_shards(tmp_path, engine_cfg, units_fixture, units, line):
    script = emit_cluster(engine_cfg, units_fixture[:units], tmp_path / "data")
    assert line in _logged(tmp_path, script)


@needs_node
def test_the_cluster_script_counts_two_shards(tmp_path, engine_cfg, units_fixture):
    many = [dict(units_fixture[0], anchor="x%d.py::f" % i) for i in range(221)]
    script = emit_cluster(engine_cfg, many, tmp_path / "data")
    assert "cluster: 2/2 shards ok" in _logged(tmp_path, script)


@needs_node
@pytest.mark.parametrize("members, line", [
    (1, "classify: 1/1 job ok, 1 member"),
], ids=["one"])
def test_the_roles_script_counts_jobs_and_members(tmp_path, engine_cfg, units_fixture, members, line):
    anchors = [u["anchor"] for u in units_fixture]
    families = [{"name": "widgets", "members": anchors[:1]}]
    script = emit_roles(engine_cfg, "C:/fake/repo", families, units_fixture, tmp_path / "data")
    assert line in _logged(tmp_path, script)


@needs_node
def test_the_roles_script_keeps_the_plural_for_two_jobs_and_two_members(
        tmp_path, engine_cfg, units_fixture):
    anchors = [u["anchor"] for u in units_fixture]
    families = [{"name": "widgets", "members": anchors[:1]},
                {"name": "gadgets", "members": anchors[1:2]}]
    script = emit_roles(engine_cfg, "C:/fake/repo", families, units_fixture, tmp_path / "data")
    answer = dict(AGENT_ANSWER, members=[{}, {}])
    assert "classify: 2/2 jobs ok, 4 members" in _logged(tmp_path, script, answer)


@needs_node
@pytest.mark.parametrize("emitter", [emit_vocab, emit_ownership], ids=["vocab", "ownership"])
def test_the_assign_scripts_count_batches_and_assignments(tmp_path, engine_cfg, units_fixture, emitter):
    script = emitter(engine_cfg, "C:/fake/repo", units_fixture, tmp_path / "data")
    assert "assign: 1/1 batch ok, 1 assignment" in _logged(tmp_path, script)
    two = dict(AGENT_ANSWER, assignments=[{}, {}])
    assert "assign: 1/1 batch ok, 2 assignments" in _logged(tmp_path, script, two)
    none = dict(AGENT_ANSWER, assignments=[])
    assert "assign: 1/1 batch ok, 0 assignments" in _logged(tmp_path, script, none)


@needs_node
def test_the_suggest_script_counts_batches_and_assessments(tmp_path, engine_cfg):
    queue = [{"anchor": "m.py::a", "file": "m.py", "hook": "a", "role": "filler",
              "family_structural": "tiles", "why": "w", "hint": "h", "evidence": "e"}]
    script = emit_suggest(engine_cfg, "C:/fake/repo", queue, {"clusters": []}, tmp_path / "data")
    assert "suggest: 1/1 batch ok, 1 assessment" in _logged(tmp_path, script)
    two = dict(AGENT_ANSWER, assessments=[{}, {}])
    assert "suggest: 1/1 batch ok, 2 assessments" in _logged(tmp_path, script, two)


@needs_node
@pytest.mark.parametrize("samples, line", [
    ([[1]], "characterize: 1 input sample proposed"),
    ([[1], [2]], "characterize: 2 input samples proposed"),
    ([], "characterize: 0 input samples proposed"),
], ids=["one", "two", "none"])
def test_the_characterize_script_counts_its_input_samples(tmp_path, engine_cfg, samples, line):
    script = emit_characterize(engine_cfg, {"id": "dupA", "size": 2}, "def f(x):\n    return x\n")
    assert line in _logged(tmp_path, script, {"inputs": samples})


@pytest.mark.parametrize("size, words", [
    (1, "FUNCTION (cluster dupA, 1 copy):"),
    (2, "FUNCTION (cluster dupA, 2 copies):"),
    (0, "FUNCTION (cluster dupA, 0 copies):"),
], ids=["one", "two", "none"])
def test_the_characterize_prompt_counts_the_copies(engine_cfg, size, words):
    script = emit_characterize(engine_cfg, {"id": "dupA", "size": size}, "def f(x):\n    return x\n")
    assert words in script


@needs_node
def test_the_explain_script_counts_batches_and_answers(tmp_path, engine_cfg):
    batch = tmp_path / "batch.json"
    batch.write_text("[]", encoding="utf-8")
    instruction = tmp_path / "instruction.txt"
    instruction.write_text("x", encoding="utf-8")
    script = emit_explain(engine_cfg, instruction, [batch])
    assert "explain: 1/1 batch ok, 1 answer" in _logged(tmp_path, script)
    two = dict(AGENT_ANSWER, answers=[{}, {}])
    assert "explain: 1/1 batch ok, 2 answers" in _logged(tmp_path, script, two)
