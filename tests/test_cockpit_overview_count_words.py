"""The Cockpit's counted words on the top bar, the Overview, the Audits jumps and the delegation explainer.

THE RULE. A number printed beside a noun reads the noun, its verb and its
pronoun in the singular at a count of exactly one, and in the plural at every
other count, zero included. A tile that shows a number above a label reads the
label by that number too ("1 structural family", "2 structural families").

Each test calls the product function that returns the finished markup and
asserts on the words it draws at the counts 0, 1 and 2 (where a count can
reach that value). The texts at 0 and at 2 are the page's texts as they stand;
only the singular at one is new where it read in the plural before.
"""
import pathlib

import jsexec
import pytest

from ambitgraph.shell import (_SHELL_JS, _audits_jumps, _deleg_explainer,
                              _deterministic_card, _overview, _run_cards,
                              _topbar, delegation_of, same_site_artifacts,
                              what_changed)

ESCAPE_JS = (pathlib.Path(__file__).resolve().parent.parent
             / "ambitgraph" / "omniscient_next" / "escape.js")


def _unit(anchor, role="filler", parent=""):
    """One draft unit of an invented run, in the shape the scan writes."""
    return {"anchor": anchor, "file": anchor.split("::")[0],
            "hook": anchor.split("::")[-1], "granularity": "component",
            "role": role, "parent": parent, "confidence": "high",
            "family_structural": "tiles", "hint": "h", "evidence": "e"}


def _cluster(index):
    """A duplicate cluster with two distinct sites, so it counts as a real finding."""
    return {"id": "dup%d" % index, "size": 2, "mean_similarity": 0.9,
            "members": [{"anchor": "a/p%d.py::f" % index, "file": "a/p%d.py" % index,
                         "line": 3},
                        {"anchor": "b/q%d.py::f" % index, "file": "b/q%d.py" % index,
                         "line": 5}]}


def _run(count, name="run-x"):
    """A map-backed run whose every chip on its card shows the same count."""
    units = ([_unit("a/x.py::u%d" % i) for i in range(3)]
             + [_unit("c/z.py::q%d" % i, role="unclear") for i in range(count)])
    return {"name": name,
            "draft": {"repo": "C:/repos/sample", "units": units,
                      "stats": {"units": count, "families": count,
                                "duplication_clusters": count}},
            "duplication": {"clusters": [_cluster(i) for i in range(count)]},
            "ratified": None, "delta": None, "baseline_name": None}


def _chip(label):
    """The tail of one chip's markup: the label's closing span and the chip's."""
    return label + "</span></div>"


# ------------------------------------------------------------ texts fixed at one

@pytest.mark.parametrize("count,words", [
    (0, "0 units described one code site"),
    (1, "1 unit described one code site"),
    (2, "2 units described one code site"),
])
def test_a_same_site_artifact_counts_its_units(count, words):
    """The reason a same-site cluster gives reads its unit count in agreement."""
    members = [{"anchor": "a/x.py::m%d" % i, "file": "a/x.py", "line": 4}
               for i in range(count)]
    rows = same_site_artifacts({"duplication": {"clusters": [
        {"id": "dupS", "members": members}]}})
    assert rows[0]["why"] == words


@pytest.mark.parametrize("count,words", [
    (0, "vs baseline: 0 new or changed-in-place units, 0 removed"),
    (1, "vs baseline: 1 new or changed-in-place unit, 0 removed"),
    (2, "vs baseline: 2 new or changed-in-place units, 0 removed"),
])
def test_the_lumped_delta_story_counts_its_units(count, words):
    """Without the baseline's own units, the delta story names one lump that agrees with its count."""
    run = {"delta": {"delta": ["a/x.py::d%d" % i for i in range(count)], "removed": []}}
    assert what_changed(run, {}) == words


@pytest.mark.parametrize("count,files_label,symbols_label", [
    (0, "files read", "symbols measured"),
    (1, "file read", "symbol measured"),
    (2, "files read", "symbols measured"),
])
def test_the_free_plane_card_labels_agree_with_their_numbers(count, files_label,
                                                              symbols_label):
    """The deterministic run's two count tiles read their labels by the number above them."""
    files = [{"path": "a/f%d.py" % i, "symbols": []} for i in range(count)]
    card = _deterministic_card({"name": "run-d", "deterministic": True,
                                "symbols": {"files": files, "totals": {"symbols": count}},
                                "scan_meta": {"repo": "C:/repos/sample"}})
    assert ("<b>%d</b><span>%s</span></div>" % (count, files_label)) in card
    assert ("<b>%d</b><span>%s</span></div>" % (count, symbols_label)) in card


@pytest.mark.parametrize("count,units,families,clusters,ruling", [
    (0, "units", "structural families", "duplicate clusters", "units need your ruling"),
    (1, "unit", "structural family", "duplicate cluster", "unit needs your ruling"),
    (2, "units", "structural families", "duplicate clusters", "units need your ruling"),
])
def test_the_run_card_chips_agree_with_their_numbers(count, units, families, clusters,
                                                     ruling):
    """The units, families, clusters and open-queue chips read their labels by their numbers."""
    card = _run_cards([_run(count)])
    assert ('<b>%d</b><span>%s</span></div>' % (count, units)) in card
    assert _chip(">" + families + "</span>") in card
    assert ('<b>%d</b><span>%s</span></div>' % (count, clusters)) in card
    assert _chip(">" + ruling + "</span>") in card


def test_a_run_card_with_no_units_stat_keeps_the_plural_label():
    """A run whose stats carry no units count draws an empty number and the plural label, as before."""
    run = _run(2)
    del run["draft"]["stats"]["units"]
    assert "<b></b><span>units</span></div>" in _run_cards([run])


@pytest.mark.parametrize("count,words", [
    (0, "0 scan runs on this disk — every count read from their artifacts just now."),
    (1, "1 scan run on this disk — every count read from its artifacts just now."),
    (2, "2 scan runs on this disk — every count read from their artifacts just now."),
])
def test_the_overview_header_counts_its_scan_runs(count, words):
    """The Overview's header line agrees with the number of runs it read."""
    runs = [_run(1, name="run-%d" % i) for i in range(count)]
    assert words in _overview(runs, [])


# --------------------------------------------- texts already right, pinned as they read

@pytest.mark.parametrize("count,words", [
    (0, "0 runs · local disk"), (1, "1 run · local disk"), (2, "2 runs · local disk")])
def test_the_top_bar_pill_counts_its_runs(count, words):
    """The top bar's run pill reads one run in the singular and every other count in the plural."""
    assert ('<span class="cp-tb-pill">%s</span>' % words) in _topbar(count)


@pytest.mark.parametrize("count,runs_words,units_words", [
    (0, "0 runs", "0 units"), (1, "1 run", "1 unit"), (2, "2 runs", "2 units")])
def test_the_audits_jumps_count_runs_and_units(count, runs_words, units_words):
    """The Scans jump counts its runs and the Code library jump counts the files it draws."""
    files = [{"path": "a/f%d.py" % i, "symbols": []} for i in range(count)]
    # one repository per run, so every run draws its own board; the files sit on the first
    runs = [{"name": "run-%d" % i, "draft": {"repo": "C:/repos/r%d" % i, "units": []},
             "symbols": {"files": files if i == 0 else []}}
            for i in range(count)]
    nav = _audits_jumps(runs, "audits-scans")
    assert ('<span class="cp-jump__count">%s</span>' % runs_words) in nav
    if runs:
        assert ('<span class="cp-jump__count">%s</span>' % units_words) in nav


@pytest.mark.parametrize("count,words", [(1, "1 unit rejected at harvest"),
                                         (2, "2 units rejected at harvest")])
def test_the_harvest_rejection_note_counts_its_units(count, words):
    """The harvest warning names the rejected units in agreement with their number."""
    run = _run(2)
    run["harvest_rejected"] = [{"reason": "probe-namespace"} for _ in range(count)]
    assert ('<div class="artnote artnote--warn">' + words) in _run_cards([run])


@pytest.mark.parametrize("count,words", [
    (1, "1 unit points at <code>c/o.py::owner</code> the same way, so a change to it "
        "would be felt in 1 place. That is what &quot;1 unit delegates to it&quot; means"),
    (2, "2 units point at <code>c/o.py::owner</code> the same way, so a change to it "
        "would be felt in 2 places. That is what &quot;2 units delegate to it&quot; means"),
])
def test_the_delegation_example_agrees_with_its_count(count, words):
    """The worked example's nouns and verbs agree with the owner's dependent count."""
    units = ([_unit("c/o.py::owner", role="structure_owner")]
             + [_unit("a/d.py::dep%d" % i, parent="c/o.py::owner") for i in range(count)])
    explainer = _deleg_explainer(delegation_of({"draft": {"units": units}}))
    assert words in explainer


def test_the_cockpit_script_carries_the_shared_word_chooser():
    """The Cockpit's page script declares countWord exactly as escape.js does, so both pages choose alike."""
    shared = jsexec.extract_fn(ESCAPE_JS.read_text(encoding="utf-8"), "countWord")
    assert jsexec.extract_fn(_SHELL_JS, "countWord") == shared


@pytest.mark.skipif(not jsexec.NODE, reason="node not available")
@pytest.mark.parametrize("count,words", [
    (0, "compared with the file on disk: 0 changed lines — the full unified diff"),
    (1, "compared with the file on disk: 1 changed line — the full unified diff"),
    (2, "compared with the file on disk: 2 changed lines — the full unified diff"),
])
def test_the_edit_diff_heading_counts_its_changed_lines(count, words):
    """The MD editor's diff heading, drawn by the page script, agrees with its line count."""
    stubs = (
        "var PE_HEAD = 'mds-diff__hd'; var PE_SHOWN = 40; var drawn = [];\n"
        "function pgOne() { return {hidden: true, firstChild: null,"
        " appendChild: function (node) { drawn.push(node); }}; }\n"
        "function pgMake(tag, cls, text) { return text; }\n"
        "function cpMdsEdits() { return {asset: {text: 'x'}}; }\n"
        "function peFileText() { return ''; }\n"
        "function cpMdsDiffLines() { var rows = [];"
        " for (var i = 0; i < PAYLOAD.count; i += 1) { rows.push(['+', 'l' + i]); }"
        " return rows; }\n")
    script = (stubs + jsexec.extract_fn(ESCAPE_JS.read_text(encoding="utf-8"), "countWord")
              + "\n" + jsexec.extract_fn(_SHELL_JS, "peDrawDiff")
              + "\npeDrawDiff({}, 'asset');\nconsole.log(JSON.stringify(drawn[0]));")
    assert jsexec.node_eval(script, {"count": count}).startswith(words)
