"""The Graph's Ledger mode: the seed's neighbours listed once each as text columns, no edges drawn.

The pins draw the Ledger from hand-made page data. build_data writes neither a
layer nor a depth on a file node, so the page as built draws one column per
file family, and the pins that read the family columns hold what the page
shows. The view also draws one column per layer, ordered by depth, when some
node carries a numeric depth; the pins that give nodes a layer and a depth
hold that drawing for the producer that will write them. The harness
runs graph.js under node, through the pane's own setMode and _render, so each
column is built from the product's _neigh() rather than from a structure
shaped by hand.

The Ledger's markup contract, which these pins read. Each column is a
one-column HTML table, so its containment is the cell's, as the Table mode's:
    a column      a table with class "sg-l-col" and data-layer="<name>",
                  or data-family="<key>" when no node carries a depth
    its head      a cell with class "sg-l-head" inside the column, whose text
                  names the layer, or begins "family: " when the column is one
    its count     an element with class "sg-l-n" inside the head, whose text
                  is the number of neighbours in the column
    a row         a table row with class "sg-l-row" holding the file's
                  Library door (data-lib="<index>") and its re-seed door
                  (data-seed="<index>"), side by side and never nested
"""
import html.parser
import re

import pytest

import jsexec
from ambitgraph.config import ScanConfig
from ambitgraph.omniscient_next import build_data
from ambitgraph.pipeline import advance
from test_page_js_graph_views_escape import DOM_STUB, HOSTILE, _sources

# the sentence the Ledger shows when no node carries a measured depth: it says how
# the columns are grouped and makes no claim about what the run measured
FAMILY_FALLBACK = "The Ledger groups the neighbours by file family."
NO_EDGES = "No proven edges on this seed."

needs_node = pytest.mark.skipif(jsexec.NODE is None,
                                reason="node is not installed")


class _LedgerReader(html.parser.HTMLParser):
    """Collects the Ledger's columns, their counts and their rows from one markup string."""

    def __init__(self):
        super().__init__()
        self.columns = []
        self.counts = []
        self.rows = []
        self.heads = []
        self.tags = []
        self._in_count = False
        self._head_tag = None
        self._in_row = None
        self._door_tag = None

    def handle_starttag(self, tag, attrs):
        """Record a column, a count holder, a row or a row's Library door as it opens.

        @param tag: the element's tag name (str)
        @param attrs: the element's attributes (list of tuple)
        @return: None
        """
        self.tags.append(tag)
        attributes = dict(attrs)
        classes = (attributes.get("class") or "").split()
        if "sg-l-col" in classes:
            # a column names its layer, or its family when no layer was measured
            self.columns.append(attributes.get("data-layer",
                                               attributes.get("data-family")))
        if "sg-l-head" in classes:
            # the head ends when an element of its own tag closes
            self._head_tag = tag
            self.heads.append("")
        if "sg-l-n" in classes:
            self._in_count = True
        if "sg-l-row" in classes:
            self._in_row = {"lib": [], "seed": [], "text": "", "name": ""}
            self.rows.append(self._in_row)
        if self._in_row is not None:
            # every door inside the open row, whichever element carries it
            if "data-lib" in attributes:
                self._in_row["lib"].append(int(attributes["data-lib"]))
                # the Library door's own text is the name the row shows for its file
                self._door_tag = tag
            if "data-seed" in attributes:
                self._in_row["seed"].append(int(attributes["data-seed"]))

    def handle_endtag(self, tag):
        """Close a count holder, a column head or a Library door when its own element closes, and a row at its end.

        @param tag: the element's tag name (str)
        @return: None
        """
        self._in_count = False
        if tag == self._head_tag:
            self._head_tag = None
        if tag == self._door_tag:
            self._door_tag = None
        if tag == "tr":
            self._in_row = None

    def handle_data(self, data):
        """Keep a column's count, and every text inside the open row and its Library door.

        @param data: one run of text (str)
        @return: None
        """
        if self._in_count and data.strip():
            self.counts.append(int(data.strip()))
        if self._head_tag is not None:
            self.heads[-1] += data
        if self._in_row is not None:
            self._in_row["text"] += data
            if self._door_tag is not None:
                self._in_row["name"] += data


RUN_LEDGER = r"""
var g = new SingleGraph(makeEl("div"), PAYLOAD.data);
var outputs = [];
PAYLOAD.filters.forEach(function(f){
  var setting = Object.assign({}, f);
  // JSON carries a list; the pane's folder filter is a Set
  if (Array.isArray(setting.folders)) { setting.folders = new Set(setting.folders); }
  g.setFilter(setting);
  g.seed = PAYLOAD.seed;
  g.setMode(PAYLOAD.mode);
  var shown = g._neigh(true);
  outputs.push({markup: WRITES[WRITES.length - 1] || "", mode: g.mode,
                inbound: Array.from(shown.IN.keys()),
                outbound: shown.OUT.map(function(r){ return r.j; }),
                // each kept entry's call sites, in the order of the lists above
                inboundSites: Array.from(shown.IN.values()).map(function(r){ return r.sites; }),
                outboundSites: shown.OUT.map(function(r){ return r.sites; })});
});
console.log(JSON.stringify(outputs));
"""


def _ledger_data(with_depth=True):
    """A payload whose seed has neighbours in three layers, both directions and both edge kinds.

    @param with_depth: False drops every depth, as the page data build_data writes carries none (bool)
    @return: the page data the graph reads (dict)
    """
    def node(uid, layer, depth, family):
        row = {"id": uid, "label": uid.split("/")[-1], "f": uid.split("/")[0],
               "d": 1, "in": 0, "ln": 5, "sy": 1, "fns": [], "others": [],
               "layer": layer, "fam": family}
        if with_depth and depth is not None:
            row["depth"] = depth
        return row
    nodes = [node("app/main.py", "app", 0, "logic"),
             node("app/cli.py", "app", 0, "scripts"),
             node("core/models.py", "core", 1, "data"),
             node("core/store.py", "core", 1, "logic"),
             node("tools/report.py", "tools", None, "scripts")]
    edges = [{"s": 1, "t": 0, "k": "call", "w": 3},
             {"s": 0, "t": 2, "k": "call", "w": 2},
             {"s": 0, "t": 3, "k": "call", "w": 1},
             {"s": 4, "t": 0, "k": "inc", "w": 1}]
    return {"nodes": nodes, "edges": edges,
            "folders": [["app", 2], ["core", 2], ["tools", 1]],
            "run": "run-00000000-0000", "repo": "repo", "engine": "test"}


def _ledger(filters=({},), data=None, seed=0, mode="ledger"):
    """Draw the Ledger once per filter setting, under node.

    @param filters: the setFilter arguments applied in turn, each followed by a draw (tuple of dict)
    @param data: the page data, or None for _ledger_data() (dict or None)
    @param seed: the index of the seeded node (int)
    @param mode: the mode asked of setMode (str)
    @return: one {markup, mode, inbound, outbound} per filter setting (list of dict)
    """
    script = DOM_STUB + _sources() + RUN_LEDGER
    payload = {"data": data or _ledger_data(), "seed": seed, "mode": mode,
               "filters": list(filters)}
    return jsexec.node_eval(script, payload)


def _read(markup):
    """Parse one Ledger markup string.

    @param markup: what the Ledger wrote (str)
    @return: the filled reader (_LedgerReader)
    """
    reader = _LedgerReader()
    reader.feed(markup)
    return reader


# every Filter control at its widest, the setting a Reset of the panel restores
EVERY = {"dir": "both", "inc": True, "call": True, "minW": 1, "folders": None}

# a sample package around the seed pkg/core.py: helper.py includes the seed and
# calls it at 2 sites and the seed includes and calls helper.py back at 1;
# heavy.py includes the seed and calls it at 3 sites; plain.py only includes it.
# Call names are 4 characters or longer, the shortest the call lane reads.
MIXED_SAMPLE = {
    "pkg/__init__.py": "",
    "pkg/core.py": ("from pkg.helper import assist\n\n"
                    "def compute():\n    return assist()\n"),
    "pkg/helper.py": ("from pkg.core import compute\n\n"
                      "def assist():\n    return 1\n\n"
                      "def again():\n    return compute() + compute()\n"),
    "pkg/heavy.py": ("from pkg.core import compute\n\n"
                     "def triple():\n    return compute() + compute() + compute()\n"),
    "pkg/plain.py": "import pkg.core\n\nVALUE = 1\n",
}


# a sample package around the seed pkg/core.py whose neighbours fall in three
# families of unequal size, so the fuller-first order differs from the order of
# the keys and from its reverse: Logic (pkg/) holds three files, Scripts
# (scripts/) two and Helpers (utils/) one. In Logic the call sites differ and
# do not follow the paths' order: mid.py calls the seed at 2 sites and the
# seed calls it back at 4, 6 in all over both directions, one file linked both
# ways; zeta.py calls the seed at 5 and alpha.py at 1. The two scripts call the
# seed at 1 site each, so the path decides which of the two comes first.
FAMILY_SAMPLE = {
    "pkg/__init__.py": "",
    "pkg/core.py": ("from pkg.mid import middle\n\n"
                    "def compute():\n    return 1\n\n"
                    "def run_all():\n    return middle() + middle() + middle() + middle()\n"),
    "pkg/mid.py": ("from pkg.core import compute\n\n"
                   "def middle():\n    return compute() + compute()\n"),
    "pkg/zeta.py": ("from pkg.core import compute\n\n"
                    "def zeta_total():\n"
                    "    return compute() + compute() + compute() + compute() + compute()\n"),
    "pkg/alpha.py": ("from pkg.core import compute\n\n"
                     "def alpha_once():\n    return compute()\n"),
    "scripts/beta_job.py": ("from pkg.core import compute\n\n"
                            "def beta_run():\n    return compute()\n"),
    "scripts/alpha_job.py": ("from pkg.core import compute\n\n"
                             "def alpha_run():\n    return compute()\n"),
    "utils/fmt.py": ("from pkg.core import compute\n\n"
                     "def format_value():\n    return compute()\n"),
}


def _scanned(tmp_path, files):
    """Scan a sample written here through the real pipeline and read the page data the Graph draws from.

    @param tmp_path: the test's own folder (Path)
    @param files: each sample file's repo-relative path and its text (dict)
    @return: the page data build_data writes for the run (dict)
    """
    repo = tmp_path / "repo"
    for rel, text in files.items():
        (repo / rel).parent.mkdir(parents=True, exist_ok=True)
        (repo / rel).write_text(text, encoding="utf-8", newline="\n")
    run = tmp_path / "run"
    advance(repo, ScanConfig(), run)
    return build_data(str(run))


def _index(data, uid):
    """The node index of one scanned file in the page data.

    @param data: the page data (dict)
    @param uid: the file's repo-relative id (str)
    @return: its index in data["nodes"] (int)
    """
    return next(i for i, node in enumerate(data["nodes"]) if node["id"] == uid)


def test_the_mode_strip_offers_a_ledger_mode():
    """The strip names the mode, so a reader can choose it."""
    assert 'data-m="ledger"' in _sources()


@needs_node
def test_setmode_keeps_the_ledger_and_draws_it_without_a_line():
    """setMode accepts the name, and the drawing is text: no svg, no line, no path."""
    out = _ledger()[0]
    assert out["mode"] == "ledger"
    markup = out["markup"]
    assert "sg-l-col" in markup, markup[:300]
    for drawn in ("<svg", "<line", "<path"):
        assert drawn not in markup, drawn


@needs_node
def test_one_column_per_layer_ordered_by_depth_each_with_its_count():
    """Columns run importer to imported; a layer with no measured depth comes last."""
    reader = _read(_ledger()[0]["markup"])
    assert reader.columns == ["app", "core", "tools"]
    assert reader.counts == [1, 2, 1]


@needs_node
def test_every_shown_neighbour_is_listed_once_with_its_direction_and_sites():
    """Each row names which way the link runs and how many call sites it has."""
    reader = _read(_ledger()[0]["markup"])
    assert sorted(row["lib"][0] for row in reader.rows if row["lib"]) == [1, 2, 3, 4]
    text = {row["lib"][0]: row["text"] for row in reader.rows if row["lib"]}
    assert "points at the seed" in text[1] and "3" in text[1]
    assert "the seed reaches it" in text[2] and "2" in text[2]
    assert "points at the seed" in text[4]


@needs_node
def test_each_row_offers_the_library_door_and_the_reseed_door_of_one_file():
    """A row opens its file's page and re-aims the graph at it, both keyed to that one file."""
    reader = _read(_ledger()[0]["markup"])
    assert reader.rows, "the Ledger drew no row, so this pin proved nothing"
    for row in reader.rows:
        assert len(row["lib"]) == 1 and row["seed"] == row["lib"], row


@needs_node
def test_a_seed_with_no_proven_edges_says_so_and_draws_no_column():
    """An absence is a sentence, never an empty set of columns."""
    data = _ledger_data()
    data["edges"] = []
    out = _ledger(data=data)[0]
    markup = out["markup"]
    # the Lanes view says the same sentence, so the mode is checked first
    assert out["mode"] == "ledger"
    assert NO_EDGES in markup
    assert "sg-l-col" not in markup


@needs_node
def test_the_ledger_lists_exactly_what_the_filter_leaves():
    """Direction, edge kind, minimum sites and folders narrow the Ledger as they narrow every mode."""
    every = {"dir": "both", "inc": True, "call": True, "minW": 1, "folders": None}
    # each setting is whole, because setFilter merges into the filter it holds
    settings = [every, dict(every, dir="in"), dict(every, call=False),
                dict(every, minW=2), dict(every, folders=["app"])]
    outputs = _ledger(filters=settings)
    for setting, out in zip(settings, outputs):
        listed = sorted(row["lib"][0] for row in _read(out["markup"]).rows
                        if row["lib"])
        shown = sorted(out["inbound"] + out["outbound"])
        assert listed == shown, setting


@needs_node
def test_a_page_with_no_depth_groups_by_family_and_says_so():
    """No depth on any node: the columns are families, each head begins "family:", and a sentence says so."""
    markup = _ledger(data=_ledger_data(with_depth=False))[0]["markup"]
    reader = _read(markup)
    assert FAMILY_FALLBACK in markup
    assert sorted(reader.columns) == ["data", "logic", "scripts"]
    assert len(reader.heads) == len(reader.columns)
    for head in reader.heads:
        assert head.startswith("family: "), head


@needs_node
def test_the_family_ledger_never_says_layer_nor_what_the_run_measured():
    """The page's data carries no layer, so nothing the family Ledger writes names one.

    Logic: the run writes its architecture layers to a file this page does not
    read, so a sentence saying the run measured none would be false; every word
    of the markup, attributes included, is read for the word "layer" and for a
    claim about what was measured.
    """
    markup = _ledger(data=_ledger_data(with_depth=False))[0]["markup"]
    assert "sg-l-col" in markup, "the Ledger drew no column, so this pin proved nothing"
    assert re.search(r"layer", markup, re.IGNORECASE) is None, markup
    assert "measured no" not in markup, markup


@needs_node
def test_a_hostile_layer_family_or_file_name_reaches_the_ledger_inert_and_whole():
    """A scanned name is data: the Ledger's column attribute, its head and each row's file name carry it escaped exactly once.

    Logic: the markup-shaped name is every neighbour's layer, family and label,
    drawn once by layer and once by family; the Ledger's own markup, never the
    whole pane's writes, must hold no live tag, and the parsed attribute, head
    and Library door text must read back the name itself, which a missing or a
    doubled escape fails. The seed keeps a plain label, because the Ledger never
    names the seed, so only the rows can carry the hostile name.
    """
    for with_depth in (True, False):
        data = _ledger_data(with_depth=with_depth)
        # every neighbour, never the seed, carries the markup-shaped layer, family and label
        for node in data["nodes"][1:]:
            node["layer"] = HOSTILE
            node["fam"] = HOSTILE
            node["label"] = HOSTILE
        markup = _ledger(data=data)[0]["markup"]
        assert "<img" not in markup, markup[:300]
        reader = _read(markup)
        assert reader.columns, "the Ledger drew no column, so this pin proved nothing"
        assert HOSTILE in reader.columns, reader.columns
        assert any(HOSTILE in head for head in reader.heads), reader.heads
        assert len(reader.rows) == 4, reader.rows
        # each row's Library door reads back the name once: no tag ate it, no escape doubled it
        for row in reader.rows:
            assert row["name"] == HOSTILE, row


@needs_node
def test_a_file_linked_both_ways_is_listed_once_with_both_directions():
    """A neighbour that points at the seed and is reached by it is one row, saying both ways with each one's sites."""
    data = _ledger_data()
    # the seed also reaches app/cli.py, which already points at it with 3 sites
    data["edges"].append({"s": 0, "t": 1, "k": "call", "w": 2})
    reader = _read(_ledger(data=data)[0]["markup"])
    files = [row["lib"][0] for row in reader.rows if row["lib"]]
    assert sorted(files) == [1, 2, 3, 4], files
    text = {row["lib"][0]: row["text"] for row in reader.rows if row["lib"]}
    assert "points at the seed" in text[1] and "the seed reaches it" in text[1], text[1]
    assert "3" in text[1] and "2" in text[1], text[1]
    # the app column holds that one file, counted once
    assert reader.counts[reader.columns.index("app")] == 1, (reader.columns, reader.counts)


@needs_node
def test_a_file_that_both_calls_and_includes_counts_only_its_call_sites_and_says_include():
    """The number a row shows is call sites alone; an include beside the calls is a word, never one more site.

    Logic: app/cli.py calls the seed at 3 sites and also includes it; the page
    data weighs that include as 1, so a row that summed the weights would say 4.
    """
    data = _ledger_data()
    data["edges"].append({"s": 1, "t": 0, "k": "inc", "w": 1})
    reader = _read(_ledger(data=data)[0]["markup"])
    text = {row["lib"][0]: row["text"] for row in reader.rows if row["lib"]}
    # worded as the Library's Connections words the same file: "include · calls ×3 sites"
    assert "calls ×3 sites" in text[1] and "include" in text[1], text[1]
    assert "4" not in text[1], text[1]


@needs_node
def test_a_two_way_file_names_the_kind_of_link_in_each_direction():
    """A file that calls the seed and is included by it says calls one way and include the other.

    Logic: app/cli.py calls the seed at 3 sites, and the seed includes app/cli.py;
    the row's two directions are read apart at the semicolon between them, so a
    kind word that belongs to one direction cannot be credited to the other.
    """
    data = _ledger_data()
    data["edges"].append({"s": 0, "t": 1, "k": "inc", "w": 1})
    reader = _read(_ledger(data=data)[0]["markup"])
    text = {row["lib"][0]: row["text"] for row in reader.rows if row["lib"]}
    inbound, outbound = text[1].split(";")
    assert "the seed reaches it" in outbound and "include" in outbound, outbound
    assert "site" not in outbound, outbound
    assert "points at the seed" in inbound and "calls ×3 sites" in inbound, inbound
    assert "include" not in inbound, inbound


RUN_STATS = r"""
var g = new SingleGraph(makeEl("div"), PAYLOAD.data);
g.seed = PAYLOAD.seed;
g.setMode(PAYLOAD.mode);
g.setFilter(PAYLOAD.filter);
console.log(JSON.stringify({stats: g._filterStats(), markup: WRITES[WRITES.length - 1] || ""}));
"""


def _stats(data, mode, filter_setting):
    """Draw one mode under one filter setting and read the Filter panel's count beside it.

    @param data: the page data (dict)
    @param mode: the mode asked of setMode (str)
    @param filter_setting: the setFilter argument (dict)
    @return: {stats, markup}: what _filterStats returns and what the mode wrote (dict)
    """
    script = DOM_STUB + _sources() + RUN_STATS
    return jsexec.node_eval(script, {"data": data, "seed": 0, "mode": mode,
                                     "filter": filter_setting})


@needs_node
def test_the_filter_count_in_ledger_mode_counts_the_files_the_ledger_lists():
    """In Ledger mode the Filter's "N of M neighbours match" counts files, as the Ledger's rows do.

    Logic: app/cli.py points at the seed and is reached by it, so it is one
    Ledger row; a count of directions would make it two. Read with every link
    shown and with a minimum of 2 sites, the count must equal the rows drawn,
    and its total the files linked at all. The Table, whose rows are
    directions, is the control: its count stays one per row.
    """
    data = _ledger_data()
    data["edges"].append({"s": 0, "t": 1, "k": "call", "w": 2})
    every = {"dir": "both", "inc": True, "call": True, "minW": 1, "folders": None}
    for setting in (every, dict(every, minW=2)):
        out = _stats(data, "ledger", setting)
        rows = [row for row in _read(out["markup"]).rows if row["lib"]]
        assert out["stats"]["match"] == len(rows), (setting, out["stats"], len(rows))
        assert out["stats"]["total"] == 4, out["stats"]
    table = _stats(data, "table", every)
    assert table["stats"]["match"] == table["markup"].count("<tr><td"), table["stats"]


def _foot(markup):
    """The text of a mode's foot line, its tags dropped.

    @param markup: what the Ledger or the Table wrote (str)
    @return: the foot's text, or "" when the markup has none (str)
    """
    found = re.search(r'<div class="sg-tfoot">(.*?)</div>', markup, re.DOTALL)
    return re.sub(r"<[^>]+>", "", found.group(1)) if found else ""


@needs_node
def test_the_foot_counts_the_neighbours_shown_and_claims_nothing_the_rows_contradict():
    """The Ledger's and the Table's foot say how many neighbours are shown, never "All", and never one kind of link.

    Logic: under a minimum of 2 sites the Filter hides two of the four files,
    so a foot saying "All" would claim the hidden ones are not there; the rows
    mix calls and includes, so a foot saying every link is the same kind of
    fact is contradicted by the rows above it.
    """
    every = {"dir": "both", "inc": True, "call": True, "minW": 1, "folders": None}
    # the Ledger by family, as the page data draws it, by layer, and the Table
    drawings = (("ledger", False), ("ledger", True), ("table", False))
    for setting in (every, dict(every, minW=2)):
        for mode, with_depth in drawings:
            out = _stats(_ledger_data(with_depth=with_depth), mode, setting)
            # a Ledger row is a file; a Table row is one direction of one file
            shown = (len(_read(out["markup"]).rows) if mode == "ledger"
                     else out["markup"].count("<tr><td"))
            foot = _foot(out["markup"])
            assert foot.startswith("%d proven neighbours shown" % shown), (mode, setting, foot)
            assert "All" not in foot and "same kind" not in foot, (mode, foot)


@needs_node
def test_the_includes_matched_but_not_proven_are_stated_in_the_lanes_words():
    """An include the scan matched by name but could not prove is counted in words, as Lanes counts it.

    Logic: the seed has two such includes out and one in. The foot states both
    counts, in the words Lanes uses for the outbound ones; a seed with none
    says nothing about them; and a seed whose only links are unproven still
    says what was matched beside the no-edges sentence.
    """
    data = _with_unproven(_ledger_data(with_depth=False))
    foot = _foot(_ledger(data=data)[0]["markup"])
    assert "+2 unproven targets · matched, not proven" in foot, foot
    assert "+1 unproven importer · matched, not proven" in foot, foot
    plain = _foot(_ledger(data=_ledger_data(with_depth=False))[0]["markup"])
    assert plain and "unproven" not in plain, plain
    # only the unproven includes stay: no proven edge, and still the count
    data["edges"] = [edge for edge in data["edges"] if edge["k"] == "unp"]
    markup = _ledger(data=data)[0]["markup"]
    assert NO_EDGES in markup and "+2 unproven targets · matched, not proven" in markup, markup


def _with_neighbour(data, uid, edge):
    """Add one more scanned file to the payload, with the one edge that links it to the seed.

    The new node copies the layerless report.py node of the tools folder, so it lands in a
    column already drawn; its label is the whole id, the way build_data labels a
    file whose base name another file shares.
    @param data: the page data to extend (dict)
    @param uid: the new file's repo-relative id (str)
    @param edge: the edge, with "s" or "t" set to None where the new file stands (dict)
    @return: the new file's node index (int)
    """
    index = len(data["nodes"])
    data["nodes"].append(dict(data["nodes"][4], id=uid, label=uid, f=uid.split("/")[0]))
    data["folders"].append([uid.split("/")[0], 1])
    # the None end of the edge is the new file
    data["edges"].append({key: (index if value is None else value) for key, value in edge.items()})
    return index


@needs_node
def test_two_neighbours_sharing_a_file_name_read_as_their_distinguishing_names():
    """Each row names its file by the page's computed label, so two files with one base name never read alike.

    Logic: two "__init__.py" files in different folders both point at the seed;
    the row's Library door must carry each node's own label, which build_data
    computes over the whole run so no two files read the same.
    """
    data = _ledger_data()
    api = _with_neighbour(data, "api/__init__.py", {"s": None, "t": 0, "k": "call", "w": 1})
    web = _with_neighbour(data, "web/__init__.py", {"s": None, "t": 0, "k": "call", "w": 1})
    reader = _read(_ledger(data=data)[0]["markup"])
    names = {row["lib"][0]: row["name"] for row in reader.rows if row["lib"]}
    assert names[api] != names[web], names
    for index, name in names.items():
        assert name == data["nodes"][index]["label"], (index, name)


@needs_node
def test_the_minimum_call_sites_compares_call_sites_alone_on_a_scanned_sample(tmp_path, no_git):
    """"Minimum call sites ×3" keeps a direction only when it has 3 call sites; an include beside them adds none.

    Logic: in the scanned sample helper.py includes the seed and calls it at 2
    sites, which the page data weighs 3 with the include, and heavy.py includes
    it and calls it at 3. Under a minimum of 3 the shared neighbour reading every
    Graph mode draws from keeps heavy.py alone, each entry it keeps has at least
    3 call sites, and the Ledger lists that one file, saying 3 sites.
    """
    data = _scanned(tmp_path, MIXED_SAMPLE)
    seed, heavy = _index(data, "pkg/core.py"), _index(data, "pkg/heavy.py")
    for mode in ("ledger", "table", "lanes"):
        out = _ledger(filters=(dict(EVERY, minW=3),), data=data, seed=seed, mode=mode)[0]
        assert out["inbound"] + out["outbound"] == [heavy], (mode, out["inbound"], out["outbound"])
        assert min(out["inboundSites"] + out["outboundSites"]) >= 3, out
    rows = _read(_ledger(filters=(dict(EVERY, minW=3),), data=data, seed=seed)[0]["markup"]).rows
    assert [row["name"] for row in rows] == ["heavy.py"], rows
    assert "calls ×3 sites" in rows[0]["text"], rows[0]["text"]


@needs_node
def test_the_family_columns_and_their_rows_keep_their_order_names_and_counts_on_a_scanned_sample(tmp_path, no_git):
    """Columns run fuller first, rows by call sites then path, heads name the family, and the foot counts files.

    Logic: the sample is scanned through the real pipeline, so the page data
    carries the run's own family rows and the names a reader sees. Logic holds
    three files, Scripts two and Helpers one, an order that is neither the keys'
    nor their reverse. In Logic, mid.py has 6 call sites over its two directions,
    zeta.py 5 and alpha.py 1, an order that is not the paths'; the two scripts
    tie at 1 and fall to the path. Each head reads "family: " with the display
    name and its count of files. mid.py is linked both ways, so the six files
    are seven directions, and the foot counts the six.
    """
    data = _scanned(tmp_path, FAMILY_SAMPLE)
    markup = _ledger(data=data, seed=_index(data, "pkg/core.py"))[0]["markup"]
    reader = _read(markup)
    assert reader.columns == ["modules", "scripts", "helpers"], reader.columns
    assert [head.strip() for head in reader.heads] == [
        "family: Logic · 3", "family: Scripts · 2", "family: Helpers · 1"], reader.heads
    order = [data["nodes"][row["lib"][0]]["id"] for row in reader.rows]
    assert order == ["pkg/mid.py", "pkg/zeta.py", "pkg/alpha.py",
                     "scripts/alpha_job.py", "scripts/beta_job.py", "utils/fmt.py"], order
    # the two-way file is one row naming both directions
    assert reader.rows[0]["text"].count("points at the seed") == 1, reader.rows[0]
    assert "the seed reaches it" in reader.rows[0]["text"], reader.rows[0]
    foot = _foot(markup)
    assert foot.startswith("6 proven neighbours shown in 3 families "), foot


@needs_node
def test_a_two_way_file_keeps_the_direction_the_minimum_leaves_out_and_marks_it():
    """A file linked both ways never reads as one-way because one direction falls under the Filter's minimum.

    Logic: app/cli.py calls the seed at 3 sites and the seed calls it back at
    2. Under a minimum of 3 the outbound direction is below the minimum; the
    row still names both directions, read apart at the semicolon, and only the
    outbound half says it is below the Filter's minimum. Files with no
    direction at the minimum are still not listed.
    """
    data = _ledger_data(with_depth=False)
    data["edges"].append({"s": 0, "t": 1, "k": "call", "w": 2})
    reader = _read(_ledger(filters=(dict(EVERY, minW=3),), data=data)[0]["markup"])
    assert [row["lib"][0] for row in reader.rows] == [1], reader.rows
    inbound, outbound = reader.rows[0]["text"].split(";")
    assert "points at the seed" in inbound and "calls ×3 sites" in inbound, inbound
    assert "below the Filter's minimum" not in inbound, inbound
    assert "the seed reaches it" in outbound and "calls ×2 sites" in outbound, outbound
    assert "below the Filter's minimum of 3 call sites" in outbound, outbound
    # with no minimum set, nothing is marked
    plain = _read(_ledger(data=data)[0]["markup"])
    assert not any("below the Filter's minimum" in row["text"] for row in plain.rows), plain.rows


def _with_unproven(data):
    """Give the seed two includes matched by name but not proven going out and one coming in.

    Each links a file of its own that nothing proven links to the seed, so no
    Ledger row lists it: the outbound ones reach gen.py of the tools folder and core/raw.py,
    the inbound one comes from core/old.py.
    @param data: the page data to extend (dict)
    @return: the same page data (dict)
    """
    _with_neighbour(data, "tools/gen.py", {"s": 0, "t": None, "k": "unp", "w": 1})
    _with_neighbour(data, "core/raw.py", {"s": 0, "t": None, "k": "unp", "w": 1})
    _with_neighbour(data, "core/old.py", {"s": None, "t": 0, "k": "unp", "w": 1})
    return data


@needs_node
def test_the_unproven_counts_obey_the_filter_in_the_ledger_and_in_lanes():
    """An include matched by name but not proven is counted only where the Filter shows that direction and includes.

    Logic: the seed has two such includes out (to tools/ and core/) and one in
    (from core/). Under Inbound the Ledger's foot and Lanes count no unproven
    target; under Outbound no unproven importer; with includes unchecked, or a
    minimum of call sites an include cannot reach, neither counts any; with only
    the app/ and tools/ folders chosen, only the target in tools/ is counted.
    """
    data = _with_unproven(_ledger_data(with_depth=False))
    settings = [dict(EVERY, dir="in"), dict(EVERY, dir="out"), dict(EVERY, inc=False),
                dict(EVERY, minW=2), dict(EVERY, folders=["app", "tools"])]
    feet = [_foot(out["markup"]) for out in _ledger(filters=settings, data=data)]
    lanes = [out["markup"] for out in _ledger(filters=settings, data=data, mode="lanes")]
    inbound, outbound, no_includes, minimum, folders = feet
    assert "unproven target" not in inbound and "+1 unproven importer" in inbound, inbound
    assert "unproven importer" not in outbound and "+2 unproven targets" in outbound, outbound
    assert "unproven" not in no_includes, no_includes
    assert "unproven" not in minimum, minimum
    assert "+1 unproven target" in folders and "+2" not in folders, folders
    assert "unproven importer" not in folders, folders
    lanes_inbound, lanes_outbound, lanes_no_includes, lanes_minimum, lanes_folders = lanes
    assert "unproven targets" not in lanes_inbound, "Lanes counts targets under Inbound"
    assert "+2 unproven targets" in lanes_outbound, "Lanes lost its unproven targets"
    assert "unproven" not in lanes_no_includes, "Lanes counts unproven includes with includes unchecked"
    assert "unproven" not in lanes_minimum, "Lanes counts unproven includes under a minimum of call sites"
    assert "+1 unproven target " in lanes_folders, "Lanes counts a target outside the chosen folders"


@needs_node
def test_a_file_listed_as_a_proven_row_is_not_also_counted_unproven():
    """The foot counts an unproven include only for a file the Ledger does not already list.

    Logic: the page data may hold a proven and an unproven include of one pair,
    because the producer keys includes by whether they resolved. Here the seed
    has unproven includes of core/models.py, which it also calls, and of
    app/cli.py, which calls it, and core/store.py has one of the seed, which
    calls store.py: all three are rows, so none is counted. One more file whose
    only link is an unproven include from the seed is the control: it is counted.
    """
    data = _ledger_data(with_depth=False)
    data["edges"] += [{"s": 0, "t": 2, "k": "unp", "w": 1},
                      {"s": 0, "t": 1, "k": "unp", "w": 1},
                      {"s": 3, "t": 0, "k": "unp", "w": 1}]
    foot = _foot(_ledger(data=data)[0]["markup"])
    assert "unproven" not in foot, foot
    _with_neighbour(data, "lib/extra.py", {"s": 0, "t": None, "k": "unp", "w": 1})
    foot = _foot(_ledger(data=data)[0]["markup"])
    assert "+1 unproven target" in foot and "unproven importer" not in foot, foot


@needs_node
def test_a_count_of_one_takes_the_singular_word():
    """The foot says "1 proven neighbour shown in 1 family", "+1 unproven target" and "+1 unproven importer".

    Logic: the seed keeps one proven neighbour, app/cli.py, and has one
    unproven include each way. Drawn by family and by layer, the foot's every
    count of one takes its noun's singular; with the proven edge gone, the
    no-edges sentence counts the unproven includes in the same words.
    """
    for with_depth, grouping in ((False, "1 family"), (True, "1 layer")):
        data = _ledger_data(with_depth=with_depth)
        data["edges"] = [edge for edge in data["edges"] if edge["s"] == 1]
        _with_neighbour(data, "tools/gen.py", {"s": 0, "t": None, "k": "unp", "w": 1})
        _with_neighbour(data, "tools/old.py", {"s": None, "t": 0, "k": "unp", "w": 1})
        foot = _foot(_ledger(data=data)[0]["markup"])
        assert foot.startswith("1 proven neighbour shown in " + grouping + " "), foot
        assert "+1 unproven target · matched, not proven" in foot, foot
        assert "+1 unproven importer · matched, not proven" in foot, foot
        # a count of one never stands before a plural noun
        for plural in ("neighbours", "families", "layers", "unproven targets", "unproven importers"):
            assert "1 " + plural not in foot, (plural, foot)
    data["edges"] = [edge for edge in data["edges"] if edge["k"] == "unp"]
    empty = _ledger(data=data)[0]["markup"]
    assert NO_EDGES in empty and "+1 unproven target · matched" in empty, empty
    assert "targets" not in empty and "importers" not in empty, empty


def _texts(markup):
    """Every text run of a drawing, in order, its tags dropped.

    @param markup: what a mode wrote (str)
    @return: the non-empty text runs (list of str)
    """
    return [run for run in re.split(r"<[^>]+>", markup) if run.strip()]


def _with_lanes(count):
    """A payload whose seed is pointed at by one file in each of `count` folders.

    @param count: how many folder lanes the seed's inbound side holds, at least 2 (int)
    @return: the page data the graph reads (dict)
    """
    data = _ledger_data(with_depth=False)
    # the base data already points at the seed from app/ and tools/
    for number in range(count - 2):
        _with_neighbour(data, "dir%d/file.py" % number, {"s": None, "t": 0, "k": "call", "w": 1})
    return data


def _with_targets(count):
    """A payload whose seed reaches `count` files by a proven edge.

    @param count: how many proven targets the seed has, at least 2 (int)
    @return: the page data the graph reads (dict)
    """
    data = _ledger_data(with_depth=False)
    # the base data already reaches core/models.py and core/store.py
    for number in range(count - 2):
        _with_neighbour(data, "out/file%d.py" % number, {"s": 0, "t": None, "k": "call", "w": 1})
    return data


@needs_node
def test_the_table_foot_takes_the_singular_word_for_one_neighbour():
    """The Table's foot says "1 proven neighbour shown" for one row and "2 proven neighbours shown" for two.

    Logic: the seed keeps the one call from app/cli.py, then also the call
    from the include of report.py in the tools folder; the Table draws a row for each direction.
    """
    one = _ledger_data(with_depth=False)
    one["edges"] = [edge for edge in one["edges"] if edge["s"] == 1]
    foot = _foot(_ledger(data=one, mode="table")[0]["markup"])
    assert foot.startswith("1 proven neighbour shown "), foot
    two = _ledger_data(with_depth=False)
    two["edges"] = [edge for edge in two["edges"] if edge["s"] in (1, 4)]
    foot = _foot(_ledger(data=two, mode="table")[0]["markup"])
    assert foot.startswith("2 proven neighbours shown "), foot


@needs_node
def test_lanes_takes_the_singular_word_for_one_unproven_target():
    """Lanes prints "+1 unproven target · matched, not proven" for one and "+2 unproven targets" for two.

    Logic: the seed has an unproven include of one file, then of a second.
    """
    one = _ledger_data(with_depth=False)
    _with_neighbour(one, "tools/gen.py", {"s": 0, "t": None, "k": "unp", "w": 1})
    lanes = _texts(_ledger(data=one, mode="lanes")[0]["markup"])
    assert "+1 unproven target · matched, not proven" in lanes, lanes
    assert not [run for run in lanes if "unproven targets" in run], lanes
    _with_neighbour(one, "core/raw.py", {"s": 0, "t": None, "k": "unp", "w": 1})
    lanes = _texts(_ledger(data=one, mode="lanes")[0]["markup"])
    assert "+2 unproven targets · matched, not proven" in lanes, lanes


@needs_node
def test_lanes_closed_tail_of_targets_takes_the_singular_word_for_one():
    """Lanes' closed tail reads "+1 more target — open" for one hidden target and "+2 more targets — open" for two.

    Logic: Lanes draws six targets and closes the rest behind one line, so a
    seed reaching 7 files hides one and a seed reaching 8 hides two.
    """
    lanes = _texts(_ledger(data=_with_targets(7), mode="lanes")[0]["markup"])
    assert "+1 more target — open" in lanes, lanes
    assert not [run for run in lanes if "more targets" in run], lanes
    lanes = _texts(_ledger(data=_with_targets(8), mode="lanes")[0]["markup"])
    assert "+2 more targets — open" in lanes, lanes


@needs_node
def test_lanes_closed_rest_of_folders_takes_the_singular_word_for_one():
    """Lanes' closed rest reads "+1 other folder · 1 file — open" for one folder and "+2 other folders · 2 files — open" for two.

    Logic: Lanes draws four folder lanes and closes the rest behind one line,
    so five folders with one file each hide one folder and six hide two.
    """
    lanes = _texts(_ledger(data=_with_lanes(5), mode="lanes")[0]["markup"])
    assert "+1 other folder · 1 file — open" in lanes, lanes
    lanes = _texts(_ledger(data=_with_lanes(6), mode="lanes")[0]["markup"])
    assert "+2 other folders · 2 files — open" in lanes, lanes


@needs_node
def test_the_columns_view_last_column_takes_the_singular_word_for_one():
    """The columns view's last column reads "1 other folder" and "1 file" for one folder and "2 other folders" and "2 files" for two.

    Logic: the view draws five folder columns and gathers the rest in a sixth,
    so six folders with one file each leave one folder and seven leave two.
    """
    columns = _texts(_ledger(data=_with_lanes(6), mode="fan")[0]["markup"])
    assert "1 other folder" in columns and "1 file" in columns, columns
    columns = _texts(_ledger(data=_with_lanes(7), mode="fan")[0]["markup"])
    assert "2 other folders" in columns and "2 files" in columns, columns


@needs_node
def test_the_seed_card_takes_the_singular_word_for_one_symbol():
    """Lanes' seed card reads "1 symbol" for a file with one symbol and "2 symbols" for one with two.

    Logic: the page data's "sy" is the seed's count of symbols.
    """
    data = _ledger_data(with_depth=False)
    data["nodes"][0]["sy"] = 1
    assert "1 symbol" in _texts(_ledger(data=data, mode="lanes")[0]["markup"])
    data["nodes"][0]["sy"] = 2
    assert "2 symbols" in _texts(_ledger(data=data, mode="lanes")[0]["markup"])


RUN_ENTRIES = r"""
new SingleGraph(makeEl("div"), PAYLOAD.data);
console.log(JSON.stringify(WRITES));
"""


@needs_node
def test_an_entry_point_takes_the_singular_word_for_one_link():
    """An entry point reads "1 link · 0 inbound" for a file with one link and "2 links" for one with two.

    Logic: the empty Graph offers the most connected files, each with its
    count of links; the page data's "d" is that count.
    """
    data = _ledger_data(with_depth=False)
    data["nodes"][0]["d"] = 2
    writes = jsexec.node_eval(DOM_STUB + _sources() + RUN_ENTRIES, {"data": data})
    runs = _texts("".join(writes))
    assert "2 links · 0 inbound · app/" in runs, runs
    assert "1 link · 0 inbound · core/" in runs, runs
    assert not [run for run in runs if run.startswith("1 links")], runs


def _site_number(text):
    """The call-site number a label prints as "×N", or None when it prints none.

    @param text: one label's or one cell's text (str)
    @return: N (int or None)
    """
    found = re.search(r"×(\d+)", text)
    return int(found.group(1)) if found else None


def _table_numbers(markup):
    """Each Table row's file, direction and Sites cell, in the order the rows are drawn.

    @param markup: what the Table wrote (str)
    @return: one (node index, "in" or "out", the cell's number or None) per row (list of tuple)
    """
    rows = []
    for row in re.findall(r"<tr><td.*?</tr>", markup, re.DOTALL):
        index = int(re.search(r'data-lib="(\d+)"', row).group(1))
        direction = "in" if "points at the seed" in row else "out"
        cell = re.search(r'<td class="sg-num">(.*?)</td>', row, re.DOTALL).group(1).strip()
        rows.append((index, direction, int(cell) if cell else None))
    return rows


def _lanes_numbers(markup):
    """The call-site number Lanes prints beside each file it draws, per direction.

    Logic: an inbound lane row is the file's name, its "library" door and,
    after the door, the "×N" text when one is drawn; an outbound box is a
    40-unit card keyed to its file, whose second line reads "<folder> · calls
    ×N sites" or "<folder> · include".
    @param markup: what Lanes wrote (str)
    @return: {(node index, "in" or "out"): the printed number or None} (dict)
    """
    numbers = {}
    # each inbound row's door, and the label drawn right after it, if any
    for index, label in re.findall(
            r'data-lib="(\d+)" style="cursor:pointer">library</text>'
            r'(?:<text x="278"[^>]*>([^<]*)</text>)?', markup):
        numbers[(int(index), "in")] = _site_number(label)
    # each outbound card, its name line, then its meta line
    for index, meta in re.findall(
            r'<rect x="856"[^>]*height="40"[^>]*data-seed="(\d+)"[^>]*/>'
            r'<text[^>]*>[^<]*</text><text[^>]*fill="var\(--muted\)">([^<]*)</text>', markup):
        numbers[(int(index), "out")] = _site_number(meta)
    return numbers


def _starburst_numbers(markup, seed):
    """The "×N" each Orbit or Radial name label prints, gathered per file.

    @param markup: what Orbit or Radial wrote (str)
    @param seed: the seed's node index, whose own name carries no number (int)
    @return: {node index: sorted printed numbers, one per labelled direction} (dict)
    """
    numbers = {}
    for index, label in re.findall(r'data-lib="(\d+)" style="cursor:pointer">([^<]*)</text>', markup):
        if int(index) != seed and _site_number(label) is not None:
            numbers.setdefault(int(index), []).append(_site_number(label))
    return {index: sorted(found) for index, found in numbers.items()}


def _two_callers_data():
    """Two files that point at the seed: one includes it and calls it at 2 sites, the other calls it at 3.

    The page data weighs the first 3, its include counted as one more site,
    and the second 3 as well, so a screen that printed the weight would read
    the two alike.
    @return: the page data the graph reads (dict)
    """
    def node(uid):
        return {"id": uid, "label": uid.split("/")[-1], "f": uid.split("/")[0],
                "d": 1, "in": 0, "ln": 5, "sy": 1, "fns": [], "others": [], "fam": "modules"}
    return {"nodes": [node("a/seed.py"), node("a/inc_and_two_calls.py"), node("a/three_calls.py")],
            "edges": [{"s": 1, "t": 0, "k": "inc", "w": 1}, {"s": 1, "t": 0, "k": "call", "w": 2},
                      {"s": 2, "t": 0, "k": "call", "w": 3}],
            "folders": [["a", 3]], "families": [{"key": "modules", "name": "Logic"}],
            "run": "run-00000000-0000", "repo": "repo", "engine": "test"}


@needs_node
def test_the_table_and_lanes_print_the_call_sites_the_minimum_compares():
    """At "Minimum call sites ×3" every Sites cell and every Lanes "×N" reads at least 3, and no row that reads 3 is hidden.

    Logic: inc_and_two_calls.py includes the seed and calls it at 2 sites;
    three_calls.py calls it at 3. The Filter's minimum compares call sites, so
    the number the Table and Lanes print beside a file must be the same call
    sites: read at ×1, the rows printing at least 3 are exactly the rows kept at
    ×3, and every number kept at ×3 is at least 3. The Table's rows run from the
    most call sites down, as its "Sites ↓" head and its foot say.
    """
    data = _two_callers_data()
    for mode, read in (("table", lambda markup: {(index, way): number for index, way, number
                                                  in _table_numbers(markup)}),
                       ("lanes", _lanes_numbers)):
        wide, narrow = (read(out["markup"]) for out in _ledger(
            filters=(dict(EVERY, minW=1), dict(EVERY, minW=3)), data=data, mode=mode))
        assert len(wide) == 2, (mode, wide)
        assert narrow and all(number is not None and number >= 3 for number in narrow.values()), (mode, narrow)
        reaching = {key for key, number in wide.items() if number is not None and number >= 3}
        assert reaching == set(narrow), (mode, wide, narrow)
    order = [number for _, _, number in _table_numbers(
        _ledger(filters=(dict(EVERY, minW=1),), data=data, mode="table")[0]["markup"])]
    assert order == sorted(order, reverse=True), order


@needs_node
def test_every_graph_screen_prints_each_directions_call_sites_and_no_number_for_an_include(tmp_path, no_git):
    """The Table, Lanes, Orbit and Radial print a direction's call sites, never a weight in which an include counts one.

    Logic: in the scanned sample helper.py includes the seed and calls it at 2
    sites, and the seed includes it and calls it back at 1; heavy.py includes the
    seed and calls it at 3; plain.py only includes it. The Table's Sites cell
    and Lanes' "×N" equal each direction's call sites, and plain.py's direction,
    an include with no call, shows no number. Orbit and Radial print "×N" only
    above one site, as they always have, so they print helper.py's 2 and
    heavy.py's 3 and nothing else.
    """
    data = _scanned(tmp_path, MIXED_SAMPLE)
    seed = _index(data, "pkg/core.py")
    helper, heavy, plain = (_index(data, "pkg/%s.py" % name) for name in ("helper", "heavy", "plain"))
    out = _ledger(data=data, seed=seed, mode="table")[0]
    sites = {(index, "in"): count for index, count in zip(out["inbound"], out["inboundSites"])}
    sites.update({(index, "out"): count for index, count in zip(out["outbound"], out["outboundSites"])})
    assert sites == {(helper, "in"): 2, (helper, "out"): 1, (heavy, "in"): 3, (plain, "in"): 0}, sites
    # what each direction's number must read: its call sites, or none for an include alone
    expected = {key: (count or None) for key, count in sites.items()}
    table = {(index, way): number for index, way, number in _table_numbers(out["markup"])}
    assert table == expected, table
    lanes = _lanes_numbers(_ledger(data=data, seed=seed, mode="lanes")[0]["markup"])
    assert lanes == expected, lanes
    for mode in ("orbit", "radial"):
        labels = _starburst_numbers(_ledger(data=data, seed=seed, mode=mode)[0]["markup"], seed)
        assert labels == {helper: [2], heavy: [3]}, (mode, labels)


@needs_node
def test_lanes_counts_no_unproven_target_for_a_file_it_lists_as_proven():
    """Lanes' "+N unproven targets" leaves out a file Lanes already draws as a proven neighbour, either way.

    Logic: the seed has an unproven include of core/models.py, which it also
    calls, and of app/cli.py, which calls it: both are drawn as proven, so
    Lanes counts neither. One more file whose only link is an unproven include
    from the seed is the control: it is counted.
    """
    data = _ledger_data(with_depth=False)
    data["edges"] += [{"s": 0, "t": 2, "k": "unp", "w": 1},
                      {"s": 0, "t": 1, "k": "unp", "w": 1}]
    lanes = _ledger(data=data, mode="lanes")[0]["markup"]
    assert "unproven" not in lanes, re.findall(r"[^>]*unproven[^<]*", lanes)
    _with_neighbour(data, "lib/extra.py", {"s": 0, "t": None, "k": "unp", "w": 1})
    lanes = _ledger(data=data, mode="lanes")[0]["markup"]
    assert "+1 unproven target " in lanes, re.findall(r"[^>]*unproven[^<]*", lanes)
