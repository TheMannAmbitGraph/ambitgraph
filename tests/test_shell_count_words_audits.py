"""Counted nouns on the Cockpit's Audits, Code library and Home screens read by their count.

A count of exactly one reads its noun, verb and pronoun in the singular; every
other count, zero included, reads the plural. Each test calls the product
function that returns the finished markup and asserts on the words a reader
sees. The first half holds the texts that once read a plural at one ("1
findings open", "1 files"); the second half pins, at the counts a place can
take, the texts that already read rightly, so choosing each word through
explain.count_word changes no text.
"""
import pytest

from ambitgraph import shell
from test_shell import run_fixture, u


def du(anchor, role="filler", parent=""):
    """One draft unit carrying a delegation parent (empty for none)."""
    unit = u(anchor, role=role)
    unit["parent"] = parent
    return unit


def delegation(units, summary=False, depth="auto"):
    """The Delegation panel of one run whose draft holds these units."""
    return shell._delegation_panel({"name": "run-x", "draft": {"units": units}},
                                   summary, "run-new", depth)


OWNER = "o/own.py::alpha"


def owner_with(n_dependents, extra=()):
    """An owner unit with n dependents pointing at it, plus any extra units."""
    return ([du(OWNER, role="structure_owner")]
            + [du(f"a/f{i}.py::fn{i}", parent=OWNER) for i in range(n_dependents)]
            + list(extra))


def dangling(n, start=0):
    """n units, each naming its own target that no unit carries."""
    return [du(f"d/f{i}.py::fn{i}", parent=f"ghost/g{i}.py::gone")
            for i in range(start, start + n)]


def scans_html(*runs, depth="auto"):
    """Every Audits > Scans panel of these runs, joined."""
    return "".join(shell._scan_audit_panels(list(runs), depth))


def two_site_cluster(cid, first="a/x.py", second="b/y.py"):
    """A duplication cluster with two distinct sites."""
    return {"id": cid, "size": 2, "mean_similarity": 0.9,
            "members": [{"anchor": f"{first}::one", "file": first, "line": 3},
                        {"anchor": f"{second}::two", "file": second, "line": 9}]}


def run_with_clusters(clusters, name="run-x", **kw):
    """The shell test run with these duplication clusters."""
    return run_fixture(name=name, duplication={"clusters": clusters}, **kw)


def feed_panel(age_minutes=5, items=None, limit=2):
    """One fresh feed panel drawing the given rows under a row limit."""
    cfg = {"id": "ci", "label": "CI"}
    data = {}
    if items is not None:
        cfg["rows"] = {"field": "items", "limit": limit,
                       "columns": [{"label": "Title", "field": "t"}]}
        data["items"] = [{"t": f"item-{i}"} for i in range(items)]
    feeds = {"ci": {"state": "fresh", "reason": None,
                    "generated_at": "2026-01-01T00:00:00+00:00",
                    "age_minutes": age_minutes, "data": data, "path": "ci.json"}}
    return shell._portal_feed_panel(cfg, feeds)


SYM = {"name": "reader", "version": "1"}


def totals_panel(files, symbols, includes, references, calls, tables):
    """The "What was read" panel over the given measured totals."""
    sym = {"totals": {"files": files, "symbols": symbols}, "instrument": SYM}
    edges = {"totals": {"includes": includes, "references": references,
                        "calls": calls, "tables": tables}, "instrument": SYM}
    return shell._library_totals_panel({"name": "run-x"}, sym, edges, 0, 0, "auto")


# ------------------------------------------------ texts that read wrongly at one

@pytest.mark.parametrize("units,text", (
    (dangling(1), "counted: 1 of 1 unit names a delegate"),
    (owner_with(1), "counted: 1 of 2 units names a delegate"),
    (owner_with(2), "counted: 2 of 3 units name a delegate"),
    (owner_with(0, dangling(2)), "counted: 2 of 3 units name a delegate"),
), ids=["one-of-one", "one-of-two", "two-of-three", "two-dangling"])
def test_the_superseded_delegation_note_keys_the_whole_set_on_its_total(units, text):
    """The partitive's noun is the whole set: "1 of 2 units", and "1 of 1 unit" only when the set is one."""
    assert text in delegation(units, summary=True)


@pytest.mark.parametrize("units,text", (
    (dangling(1), "<b>1</b> of <b>1</b> unit. Every edge"),
    (owner_with(1), "<b>1</b> of <b>2</b> units. Every edge"),
    (owner_with(2), "<b>2</b> of <b>3</b> units. Every edge"),
), ids=["one", "two", "three"])
def test_the_delegation_facts_line_names_its_unit_total_by_the_total(units, text):
    """The facts line reads "of 1 unit" for a one-unit scan and "of 3 units" otherwise."""
    assert text in delegation(units)


@pytest.mark.parametrize("extra,text", (
    (1, "the other 1 target rides the draft map (map/draft_map.json)."),
    (2, "the other 2 targets ride the draft map (map/draft_map.json)."),
), ids=["one", "two"])
def test_the_dangling_remainder_reads_by_its_count(extra, text):
    """Past the dangling cap, the remainder is "1 target rides", "2 targets ride"."""
    assert text in delegation(dangling(shell._DANGLING_CAP + extra))


@pytest.mark.parametrize("clusters,lead,open_text", (
    ([two_site_cluster("dupA")], "<b>1 finding</b>", "· 1 finding open"),
    ([two_site_cluster("dupA"), two_site_cluster("dupB", "c/z.py", "d/w.py")],
     "<b>2 findings</b>", "· 2 findings open"),
), ids=["one", "two"])
def test_the_burn_down_line_reads_its_findings_by_count(clusters, lead, open_text):
    """The findings lead and the open count read "1 finding" and "1 finding open" at one."""
    html = scans_html(run_with_clusters(clusters))
    assert lead in html
    assert open_text in html


def test_the_burn_down_line_keeps_its_plural_at_zero_open():
    """A ruled-out open count of zero keeps "0 findings open"."""
    run = run_with_clusters(
        [two_site_cluster("dupA")],
        merge_carry=[{"cluster_id": "dupA", "status": "built"}])
    assert "· 0 findings open" in scans_html(run)


@pytest.mark.parametrize("families,text", (
    ([{"name": "tiles", "members": ["a/x.py::one"]}],
     "This run&#39;s 1 family rides its draft map"),
    ([{"name": "tiles", "members": ["a/x.py::one"]},
      {"name": "rows", "members": ["b/y.py::three"]}],
     "This run&#39;s 2 families ride its draft map"),
), ids=["one", "two"])
def test_the_superseded_families_note_reads_by_count(families, text):
    """A superseded run's families note reads "1 family rides" and "2 families ride"."""
    old = run_fixture(name="run-old")
    old["draft"] = dict(old["draft"], families=families)
    new = run_fixture(name="run-new", baseline_name="run-old")
    assert text in scans_html(old, new)


def test_a_family_row_counts_its_members_by_count():
    """A family row's member count reads "1 unit" for one member and "2 units" for two."""
    run = run_fixture()
    run["draft"] = dict(run["draft"], families=[
        {"name": "solo", "members": ["a/x.py::one"]},
        {"name": "pair", "members": ["a/x.py::one", "b/y.py::three"]}])
    html = scans_html(run)
    assert '<b>solo</b> <span class="count">1 unit</span>' in html
    assert '<b>pair</b> <span class="count">2 units</span>' in html


@pytest.mark.parametrize("n,text", (
    (0, "0 files · 0 symbols · 0 include edges · 0 references · 0 call edges"
        " · 0 table touches (by"),
    (1, "1 file · 1 symbol · 1 include edge · 1 reference · 1 call edge"
        " · 1 table touch (by"),
    (2, "2 files · 2 symbols · 2 include edges · 2 references · 2 call edges"
        " · 2 table touches (by"),
), ids=["zero", "one", "two"])
def test_the_what_was_read_totals_read_by_count(n, text):
    """Each measured total reads its noun by its own count: "1 file", "1 table touch"."""
    assert text in totals_panel(n, n, n, n, n, n)


@pytest.mark.parametrize("n,text", (
    (0, "0 files · 0 symbols · stamp"),
    (1, "1 file · 1 symbol · stamp"),
    (2, "2 files · 2 symbols · stamp"),
), ids=["zero", "one", "two"])
def test_the_other_scans_line_reads_by_count(n, text):
    """A summarized scan's line reads "1 file · 1 symbol" at one."""
    other = {"name": "run-old", "symbols": {"totals": {"files": n, "symbols": n},
                                            "generated_at": "s"}}
    assert text in shell._library_other_panel([other], {})


@pytest.mark.parametrize("items,text", (
    (3, "1 more row in the feed, not drawn here (the limit cap)."),
    (4, "2 more rows in the feed, not drawn here (the limit cap)."),
), ids=["one", "two"])
def test_the_feed_rows_remainder_reads_by_count(items, text):
    """Past a feed's row limit, the remainder reads "1 more row", "2 more rows"."""
    assert text in feed_panel(items=items)


# ------------------------------- texts that already read rightly, pinned at each count

@pytest.mark.parametrize("hours,text", (
    (0.0, "1 minute old"), (1 / 60, "1 minute old"), (2 / 60, "2 minutes old"),
    (1.0, "1 hour old"), (2.0, "2 hours old"),
    (48.0, "2 days old"), (72.0, "3 days old"),
))
def test_age_words_read_by_count(hours, text):
    """An age reads "1 minute", "2 hours", "3 days"; the floor is one minute and two days."""
    assert shell._age_words(hours) == text


@pytest.mark.parametrize("drawn,undrawn,depth,text", (
    (0, 0, "full", "the search box filters all 0 unit rows drawn on this screen."),
    (1, 0, "full", "the search box filters all 1 unit row drawn on this screen."),
    (2, 0, "full", "the search box filters all 2 unit rows drawn on this screen."),
    (1, 1, "auto", "the search box filters the 1 unit row drawn on this screen; "
                   "<b>1 more</b> is not drawn"),
    (2, 2, "auto", "the search box filters the 2 unit rows drawn on this screen; "
                   "<b>2 mores</b> are not drawn"),
))
def test_the_search_note_reads_by_count(drawn, undrawn, depth, text):
    """The search scope reads "1 unit row ... is not drawn" at one and the plural otherwise."""
    assert text in shell._library_search_note(drawn, undrawn, depth)


@pytest.mark.parametrize("n,text", (
    (0, "0 groups in this portal."), (1, "1 group in this portal."),
    (2, "2 groups in this portal."),
))
def test_the_home_sub_line_reads_by_count(n, text):
    """The Home sub-line reads "1 group" at one."""
    assert shell._default_home_sub(n) == text


@pytest.mark.parametrize("n,text", (
    (0, ""),
    (1, "1 group holds no tile to draw here and is not drawn."),
    (2, "2 groups hold no tile to draw here and are not drawn."),
))
def test_the_omitted_groups_note_reads_by_count(n, text):
    """The omitted-groups note agrees its noun and both verbs with its count."""
    assert shell._omitted_groups_note(n) == text


@pytest.mark.parametrize("n,text", (
    (1, "An assistant generated 1 new unit for unmapped ambits"),
    (2, "An assistant generated 2 new units for unmapped ambits"),
))
def test_the_disclosures_lead_reads_by_count(n, text):
    """The disclosures lead reads "1 new unit" at one."""
    run = {"disclosures": [{"description": f"d{i}"} for i in range(n)]}
    assert text in shell._disclosures_panel(run)


@pytest.mark.parametrize("peers,text", (
    (0, "— 0 other sites.</div>"), (1, "— 1 other site.</div>"),
    (2, "— 2 other sites.</div>"),
))
def test_the_judged_strip_counts_other_sites_by_count(peers, text):
    """A unit's duplicate-cluster line reads "1 other site" at one."""
    members = [{"file": "a/x.py", "line": 1}] + [
        {"file": f"p/{i}.py", "line": 1} for i in range(peers)]
    dup = {"clusters": [{"id": "dupA", "members": members}]}
    assert text in shell._library_judged_strip("a/x.py", dup, None, None)


@pytest.mark.parametrize("n,chip,clause", (
    (1, '<span class="lib-pill">unknown SQL · 1 site</span>',
     "no table name is claimed for it, never"),
    (2, '<span class="lib-pill">unknown SQL · 2 sites</span>',
     "no table name is claimed for these, never"),
))
def test_unknown_sql_reads_its_sites_by_count(n, chip, clause):
    """The unknown-SQL chip and its fold read "1 site ... for it" at one, "2 sites ... for these" at two."""
    row = shell._library_unit_row({"uid": "a/x.jsp", "symbols": [], "lines": 3}, None, [],
                                  [{"op": "unknown"}] * n, None, None, None, with_fold=True)
    assert row.count(chip) == 2
    assert clause in row


def library_files(n, family="fam", group="g"):
    """n file-plane rows of one family and one group."""
    return [{"uid": f"{group}/f{i}.py", "group": group, "family": family, "symbols": []}
            for i in range(n)]


@pytest.mark.parametrize("n", (0, 1, 2))
def test_a_family_board_title_reads_by_count(n):
    """A family board's title reads "fam — 1 unit" at one."""
    html = shell._library_family_panel({"name": "run-x"}, "fam", library_files(n),
                                       None, None, None, None, "auto")
    assert f"fam — {n} unit{'' if n == 1 else 's'} — run-x" in html


@pytest.mark.parametrize("n,text", (
    (1, '<code>g</code> <span class="lib-pill">1 unit</span>'),
    (2, '<code>g</code> <span class="lib-pill">2 units</span>'),
))
def test_a_group_chip_reads_by_count(n, text):
    """A directory group chip reads "1 unit" at one."""
    html = shell._library_family_panel({"name": "run-x"}, "fam", library_files(n),
                                       None, None, None, None, "auto")
    assert text in html


@pytest.mark.parametrize("extra,text", (
    (1, "<b>1 more drawn unit</b> carries no fold"),
    (2, "<b>2 more drawn units</b> carry no fold"),
))
def test_the_no_fold_note_agrees_its_verb(extra, text):
    """Past the fold cap, "1 more drawn unit carries" and "2 more drawn units carry"."""
    html = shell._library_family_panel(
        {"name": "run-x"}, "fam", library_files(shell._LIB_FOLD_CAP + extra),
        None, None, None, None, "auto")
    assert text in html


def test_the_families_chips_read_by_count():
    """Each family chip reads its units and symbols by count, the Unclassified chip too."""
    files = ([{"uid": "a.py", "family": "one", "symbols": [{"name": "s"}]}]
             + [{"uid": f"b{i}.py", "family": "two", "symbols": [{"name": "s"}]}
                for i in range(2)]
             + [{"uid": "c.py", "family": None, "symbols": []}])
    html = shell._library_families_panel({"name": "run-x"}, files)
    assert ('<b>one</b> <span class="lib-pill">1 unit</span> '
            '<span class="lib-pill">1 symbol</span>') in html
    assert ('<b>two</b> <span class="lib-pill">2 units</span> '
            '<span class="lib-pill">2 symbols</span>') in html
    assert '<b>Unclassified</b> <span class="lib-pill">1 unit</span>' in html
    files.append({"uid": "d.py", "family": None, "symbols": []})
    html = shell._library_families_panel({"name": "run-x"}, files)
    assert '<b>Unclassified</b> <span class="lib-pill">2 units</span>' in html


@pytest.mark.parametrize("n,text", (
    (1, "<code>max_file_bytes</code> excluded 1 file — big:"),
    (2, "<code>max_file_bytes</code> excluded 2 files — big:"),
))
def test_an_excluded_bound_reads_its_files_by_count(n, text):
    """A coverage bound that cost files reads "excluded 1 file" at one."""
    run = {"name": "run-x", "coverage_bounds": {"bounds": [
        {"bound": "max_file_bytes", "excluded_count": n, "description": "big",
         "excluded_files": [f"f{i}" for i in range(n)]}]}}
    sym = {"totals": {"files": 1, "symbols": 1}, "instrument": SYM}
    assert text in shell._library_totals_panel(run, sym, None, 0, 0, "auto")


@pytest.mark.parametrize("readers,writers,text", (
    (1, 0, "t — 1 reader, 0 writers</span>"),
    (2, 1, "t — 2 readers, 1 writer</span>"),
    (0, 2, "t — 0 readers, 2 writers</span>"),
))
def test_a_busiest_table_chip_reads_by_count(readers, writers, text):
    """A table chip reads "1 reader" and "1 writer" at one."""
    edges = {"table_index": {"t": {"readers": readers, "writers": writers}}}
    assert text in shell._library_tables_panel({"name": "run-x"}, edges, "auto")


def library_run(name, repo, n_files):
    """A run carrying a symbols plane of n files."""
    return {"name": name, "draft": {"repo": repo},
            "symbols": {"files": [{"uid": f"f{i}.py", "symbols": []} for i in range(n_files)],
                        "totals": {"files": n_files, "symbols": 0},
                        "generated_at": "2026-01-01T00:00:00Z", "instrument": SYM}}


@pytest.mark.parametrize("runs,text", (
    ([library_run("run-a", "C:/repos/a", 1)], "1 run drawn (run-a), 1 file read;"),
    ([library_run("run-a", "C:/repos/a", 1), library_run("run-b", "C:/repos/b", 1)],
     "2 runs drawn (run-a, run-b), 2 files read;"),
    ([library_run("run-a", "C:/repos/a", 0)], "1 run drawn (run-a), 0 files read;"),
), ids=["one", "two", "zero-files"])
def test_the_code_library_hero_reads_by_count(runs, text):
    """The Code library hero reads "1 run drawn ... 1 file read" at one."""
    assert text in shell._audits_library(runs)


@pytest.mark.parametrize("n,text", (
    (0, "— 0 minutes ago · verdict: fresh"), (1, "— 1 minute ago · verdict: fresh"),
    (2, "— 2 minutes ago · verdict: fresh"),
))
def test_a_feed_age_reads_by_count(n, text):
    """A feed's age reads "1 minute ago" at one."""
    assert text in feed_panel(age_minutes=n)


@pytest.mark.parametrize("units,text", (
    (owner_with(1, dangling(1)),
     "(1 names a mapped unit · 1 names a target not mapped as a unit)"),
    (owner_with(2, dangling(2)),
     "(2 name a mapped unit · 2 name a target not mapped as a unit)"),
))
def test_the_superseded_split_agrees_its_verbs(units, text):
    """The superseded note's split reads "1 names", "2 name"."""
    assert text in delegation(units, summary=True)


@pytest.mark.parametrize("units,texts", (
    (owner_with(1, dangling(1)),
     ("<b>1</b> edge names another mapped unit",
      "<b>1</b> names something this scan did not map",
      "<b>1</b> unit carries no record",
      "1 unit delegates to it</span>",
      "1 edge onto 1 named target.</b> This is a ",
      " name that matches no unit anchor in this scan",
      "named by 1 unit · not mapped")),
    (owner_with(2, dangling(2) + [du("p/plain.py::solo")]),
     ("<b>2</b> edges name another mapped unit",
      "<b>2</b> name something this scan did not map",
      "<b>2</b> units carry no record",
      "2 units delegate to it</span>",
      "2 edges onto 2 named targets.</b> These are ",
      " names that match no unit anchor in this scan",
      "named by 1 unit · not mapped")),
), ids=["one", "two"])
def test_the_delegation_populations_agree_by_count(units, texts):
    """Each delegation population, owner row and dangling header agrees noun and verb with its count."""
    html = delegation(units)
    for text in texts:
        assert text in html, text


def test_the_re_sum_is_drawn_only_with_every_part_present_and_stays_plural():
    """The re-sum line needs all three populations, so its edges are two or more and its units three or more."""
    assert ("The parts re-sum: 1 + 1 = 2 edges; 2 + 1 = 3 units."
            in delegation(owner_with(1, dangling(1))))
    assert "re-sum" not in delegation(owner_with(1))


def test_a_dangling_row_names_two_units():
    """A dangling target named by two units reads "named by 2 units"."""
    units = [du(f"d/f{i}.py::fn{i}", parent="ghost/g.py::gone") for i in range(2)]
    assert "named by 2 units · not mapped" in delegation(units)


@pytest.mark.parametrize("n,text", (
    (1, "1 consolidation landed — no longer duplicated"),
    (2, "2 consolidations landed — no longer duplicated"),
))
@pytest.mark.parametrize("with_findings", (True, False), ids=["findings", "clean"])
def test_landed_consolidations_read_by_count(n, text, with_findings):
    """The landed segment reads "1 consolidation landed" at one, with findings and without."""
    clusters = [two_site_cluster("dupA")] if with_findings else []
    run = run_with_clusters(clusters, merge_carry=[
        {"cluster_id": f"dupL{i}", "status": "landed"} for i in range(n)])
    assert text in scans_html(run)


def test_a_finding_card_reads_its_areas_by_count():
    """A finding card reads "across 1 area" at one and "across 3 areas" at three."""
    html = scans_html(run_fixture())
    assert "<span>2 copies across 1 area</span>" in html
    assert "<span>3 copies across 3 areas</span>" in html


@pytest.mark.parametrize("n,text", (
    (1, "1 same-site scan artifact excluded"),
    (2, "2 same-site scan artifacts excluded"),
    (1, "not copies; it is not a duplication finding."),
    (2, "not copies; they are not duplication findings."),
))
def test_same_site_artifacts_read_by_count(n, text):
    """The same-site note reads "1 same-site scan artifact" and "it is not a duplication finding" at one."""
    clusters = [{"id": f"dupS{i}", "members": [
        {"anchor": f"s/{i}.py::a", "file": f"s/{i}.py", "line": 1},
        {"anchor": f"s/{i}.py::b", "file": f"s/{i}.py", "line": 1}]} for i in range(n)]
    assert text in scans_html(run_with_clusters(clusters))
