"""Security pins for the Python half of the escaping contract: one pin per
sink in the per-sink table.

Every pin renders ONE sink's real Python output twice through the real
renderer: once with a benign value and once with a hostile value in the
exact data field that reaches that sink. Both renders are parsed with the
standard library `html.parser.HTMLParser` (entity references decoded), and
compared. A pin never imports `ambitgraph.html_safe` -- it tests behaviour
through the renderers themselves, so it passes only while each renderer
calls that module's `esc` / `safe_href` / `script_json` at the sink.

Two assertions, reused by every pin that renders arbitrary markup:

  INERT   -- the hostile render introduces no element or attribute the
             benign render did not already have, and no href/src/action/
             formaction attribute resolves to a scheme outside
             {"", "http", "https", "mailto"}.
  LITERAL -- the hostile string shows up as itself, in the page text or
             inside one attribute's value, never double-escaped.

A few sinks need a narrower version of this contract, documented at each
pin:
  * the slug sink (report.py's `_def_id`) is guarded by SANITIZING the
    slug, not escaping it, so its hostile text never survives as a
    literal string -- that pin checks INERT only.
  * the portal link href sink is guarded by REFUSING the url outright, so
    its hostile text never survives as a literal string either -- that
    pin checks the rendered href's scheme instead of LITERAL.
  * the designation sink renders through the whole screen, one case
    per branch, with a value carrying the shell's own emphasis tags: they
    must show as text, never stripped, and its ampersand escaped once.
  * the AMBIT_DATA script sink carries its payload as JSON, not HTML, so
    its pin checks the JSON text directly for stray "<" characters.
"""
import html.parser
import json
import re
from urllib.parse import urlsplit

import pytest

from ambitgraph import duplication as duplication_module
from ambitgraph import merge as merge_module
from ambitgraph import omniscient_next
from ambitgraph import portal as portal_module
from ambitgraph import report
from ambitgraph import shell

from test_report import u as report_unit
from test_shell import run_fixture
from test_shell_library import lib_run, sym_file
from test_shell_urcode_next import EDGES_FIXTURE, SYMBOLS_FIXTURE

# the benign marker every pin's "nothing is wrong here" render carries in
# the one data field under test
BENIGN = "BENIGN"

# the hostile marker for every text/attribute sink: a markup breakout
# (new element, new attribute) plus the three characters that must be
# entity-escaped to stay literal (", ', &)
HOSTILE = "<img src=x onerror=alert(1)>\"'&"

# the hostile marker for a sink whose value is interpolated straight into
# an href -- a scheme a browser will execute on click, never markup
HOSTILE_URL = "javascript:alert(1)"

# the hostile marker for the one sink that sanitizes rather than
# escapes (report.py's run-slug id builder) -- the public helper takes
# this straight from a caller, so it never passes through _safe_slug
HOSTILE_SLUG = 'x"><img src=x onerror=alert(1)>'

# the hostile marker for the AMBIT_DATA script sink: a scanned file/folder
# name holding an HTML comment opener, which a "</" -only replace never
# touches
HOSTILE_SCAN_NAME = "<!--<img src=x onerror=alert(1)>"

# attributes whose value is a URL: a hostile scheme here is executable,
# not merely cosmetic, so every pin's INERT check validates these too
_URL_ATTRIBUTES = {"href", "src", "action", "formaction"}

# the only schemes a rendered link from a guarded sink may resolve to
_ALLOWED_SCHEMES = {"", "http", "https", "mailto"}


class _RenderedShape:
    """One render's structural shape, collected while parsing.

    `tag_shape` is the ordered list of (tag name, sorted attribute names)
    for every start tag -- the INERT check compares this list between a
    benign and a hostile render, so any element or attribute the template
    itself did not write shows up as a mismatch. `text` is every piece of
    decoded text content, joined. `attribute_values` is every attribute's
    decoded value, in document order. `url_schemes` is the decoded scheme
    of every href/src/action/formaction value.
    """

    def __init__(self):
        self.tag_shape = []
        self.text_chunks = []
        self.attribute_values = []
        self.url_schemes = []

    def joined_text(self) -> str:
        """Concatenate every text chunk seen so far into one string."""
        return "".join(self.text_chunks)


class _ShapeParser(html.parser.HTMLParser):
    """Walk one rendered HTML fragment and record its `_RenderedShape`.

    `convert_charrefs=True` decodes entity references before they reach
    `handle_data`/attribute values, so a correctly escaped hostile value
    comes back as its own literal text -- exactly what the LITERAL check
    compares against, and exactly what lets one parser serve both the
    raw-and-broken render of an unescaped sink and the escaped-and-decoded
    render of an escaped one.
    """

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.shape = _RenderedShape()

    def handle_starttag(self, tag, attrs):
        """Record the tag's name/attribute-name shape, then every
        attribute's decoded value and, for a URL-carrying attribute, its
        scheme."""
        attribute_names = sorted(name for name, _value in attrs)
        self.shape.tag_shape.append((tag, attribute_names))
        for name, value in attrs:
            if value is None:
                # a boolean attribute (no "=value" at all) carries no
                # string to check
                continue
            self.shape.attribute_values.append(value)
            if name in _URL_ATTRIBUTES:
                self.shape.url_schemes.append(urlsplit(value).scheme.lower())

    def handle_data(self, data):
        """Record one run of decoded text content."""
        self.shape.text_chunks.append(data)


def parse_fragment(html_text: str) -> _RenderedShape:
    """Parse one rendered HTML fragment and return its structural shape."""
    parser = _ShapeParser()
    parser.feed(html_text)
    parser.close()
    return parser.shape


def assert_inert(benign_html: str, hostile_html: str) -> None:
    """Assert the hostile render is structurally IDENTICAL to the benign
    one: same tags, same attribute names, in the same order, and no link
    attribute resolves to a disallowed scheme.

    Used alone only for the one sink that sanitizes its value instead of
    escaping it, so the hostile text never survives as a literal string.
    """
    benign_shape = parse_fragment(benign_html)
    hostile_shape = parse_fragment(hostile_html)
    assert hostile_shape.tag_shape == benign_shape.tag_shape, (
        "the hostile render added, removed or renamed an element or "
        "attribute the benign render did not have: "
        f"{hostile_shape.tag_shape!r} != {benign_shape.tag_shape!r}")
    for scheme in hostile_shape.url_schemes:
        assert scheme in _ALLOWED_SCHEMES, (
            f"a link-carrying attribute resolved to disallowed scheme "
            f"{scheme!r}")


def assert_inert_and_literal(benign_html: str, hostile_html: str,
                             hostile_value: str = HOSTILE) -> None:
    """The standard pin assertion: the hostile render must be INERT (see
    `assert_inert`) AND the hostile value must appear LITERALLY -- as text
    or inside one attribute's value -- never double-escaped and never
    silently dropped."""
    assert_inert(benign_html, hostile_html)
    hostile_shape = parse_fragment(hostile_html)
    found_in_text = hostile_value in hostile_shape.joined_text()
    # a substring, not an exact match: some sinks print the value after a
    # fixed prefix inside one attribute (href="#{token}", href="#/{target}"),
    # and a double-escaped value still fails here, since it decodes to the
    # `&lt;...` form rather than to the hostile text
    found_as_attribute = any(hostile_value in value
                             for value in hostile_shape.attribute_values)
    assert found_in_text or found_as_attribute, (
        f"the hostile value {hostile_value!r} did not appear literally in "
        f"text or inside an attribute value of the hostile render -- it "
        f"was either dropped or double-escaped")


# ===========================================================================
# ambitgraph/report.py -- the Ratify screen
# ===========================================================================

def _one_cluster_dup(member_line_value, member_drift_value,
                     cluster_similarity_value, cluster_drift_value):
    """Build a minimal duplication.json shape with exactly one real
    (non-same-site) cluster, so it is trivially the explainer's chosen
    example and always renders in the drift report below it. The two
    members sit at different files/lines so `is_same_site` never collapses
    them into a phantom."""
    return {
        "clusters": [{
            "id": "dup001", "medoid": "a.py::one",
            "mean_similarity": cluster_similarity_value,
            "mean_drift": cluster_drift_value,
            "members": [
                {"anchor": "a.py::one", "file": "a.py",
                 "line": member_line_value, "drift": member_drift_value},
                {"anchor": "b.py::two", "file": "b.py", "line": 2,
                 "drift": 0.0},
            ],
        }],
        "unanchored": [], "too_short": [],
        "stats": {"units_with_snippets": 2},
    }


_MINIMAL_DRAFT = {"repo": "C:/fake/repo", "engine": "ambitgraph 0.1.0",
                 "units": [], "families": [], "stats": {}}


def test_a_hostile_duplicate_cluster_example_renders_as_text_on_the_ratify_screen():
    """One cluster's member line/drift and the cluster's own similarity/
    drift all reach the page raw: the explainer's "example from your scan"
    clause (report.py:694), and the drift-report card for the same cluster
    (report.py:1271, 1291, 1293)."""
    benign_html = report.ratify_screen(
        _MINIMAL_DRAFT, _one_cluster_dup(BENIGN, BENIGN, BENIGN, BENIGN))
    hostile_html = report.ratify_screen(
        _MINIMAL_DRAFT, _one_cluster_dup(HOSTILE, HOSTILE, HOSTILE, HOSTILE))
    assert_inert_and_literal(benign_html, hostile_html)


def test_a_hostile_fingerprinted_unit_count_renders_as_text_on_the_ratify_drift_report(
        monkeypatch):
    """`dstats.get("units_with_snippets", 0)` reaches the drift report's
    opening sentence raw (report.py:1241). `real_cluster_rate` divides by
    this same field earlier in the same render, which would raise before
    the sink ever ran for a non-numeric value -- stubbed out here so the
    SINK is exercised on its own, independent of that unrelated division."""
    monkeypatch.setattr(duplication_module, "real_cluster_rate",
                        lambda duplication_artifact: None)
    empty_clusters_dup = {"clusters": [], "unanchored": [], "too_short": []}
    benign_html = report.ratify_screen(
        _MINIMAL_DRAFT,
        dict(empty_clusters_dup, stats={"units_with_snippets": BENIGN}))
    hostile_html = report.ratify_screen(
        _MINIMAL_DRAFT,
        dict(empty_clusters_dup, stats={"units_with_snippets": HOSTILE}))
    assert_inert_and_literal(benign_html, hostile_html)


def test_a_hostile_cluster_peer_line_renders_as_text_on_a_ratify_queue_card():
    """A duplicate cluster's OTHER member (not the queue card's own unit)
    renders its file:line raw in the card's evidence line (report.py:893),
    reached through the real leverage-sort/queue-render path."""

    def _draft_and_dup(peer_line_value):
        # one queued unit ("a.py::x") whose cluster also holds a peer
        # member ("b.py::y") -- the peer's line is the field under test
        queued_unit = report_unit("a.py::x", role="unclear")
        dup = {
            "clusters": [{
                "id": "dup001", "size": 2, "medoid": "a.py::x",
                "mean_similarity": 0.9, "mean_drift": 0.05,
                "members": [
                    {"anchor": "a.py::x", "file": "a.py", "line": 1,
                     "drift": 0.0},
                    {"anchor": "b.py::y", "file": "b.py",
                     "line": peer_line_value, "drift": 0.0},
                ],
            }],
            "unanchored": [], "too_short": [],
            "stats": {"units_with_snippets": 2},
        }
        draft = {"repo": "C:/fake/repo", "engine": "ambitgraph 0.1.0",
                "units": [queued_unit], "families": [], "stats": {}}
        return draft, dup

    benign_draft, benign_dup = _draft_and_dup(BENIGN)
    hostile_draft, hostile_dup = _draft_and_dup(HOSTILE)
    benign_html = report.ratify_screen(benign_draft, benign_dup)
    hostile_html = report.ratify_screen(hostile_draft, hostile_dup)
    assert_inert_and_literal(benign_html, hostile_html)


def test_a_hostile_cluster_size_renders_as_text_on_a_ratify_queue_card_built_directly():
    """`_qcard` is called directly with a crafted `cluster`, bypassing
    `leverage_sort`'s own size-negating sort key entirely (the guard that
    otherwise keeps `cluster["size"]` numeric upstream): the SINK alone
    carries `cluster["size"]` raw into `data-cluster-size="..."`
    (report.py:868) and into the copies-count sentence (report.py:896)."""

    def _render(cluster_size_value):
        queue_item = {"anchor": "a.py::x", "why": "test reason"}
        cluster = {
            "id": "dup001", "size": cluster_size_value,
            "mean_similarity": 0.9, "mean_drift": 0.05,
            "members": [
                {"anchor": "a.py::x", "file": "a.py", "line": 1,
                 "drift": 0.0},
                {"anchor": "b.py::y", "file": "b.py", "line": 2,
                 "drift": 0.0},
            ],
        }
        return report._qcard(0, queue_item, None, cluster, "slug1")

    benign_html = _render(BENIGN)
    hostile_html = _render(HOSTILE)
    assert_inert_and_literal(benign_html, hostile_html)


def test_a_hostile_bulk_group_count_renders_as_text_on_the_ratify_screen(
        monkeypatch):
    """`g["count"]` is always `len(...)` in practice (`queue_units`'s own
    construction), so `queue_units` is stubbed here to hand back a group
    whose count is the hostile value directly -- the SINK alone carries it
    raw into "<count> units" (report.py:1170)."""

    def _render(group_count_value):
        def fake_queue_units(units):
            # one open bulk group, its count set directly rather than
            # derived from len(), to test the render SINK alone
            group = {"key": ("tiles", "filler", "tile"),
                     "count": group_count_value,
                     "members": [{"anchor": "a.py::x", "hint": "h"}]}
            return [group], []

        monkeypatch.setattr(report, "queue_units", fake_queue_units)
        return report.ratify_screen(
            _MINIMAL_DRAFT,
            {"clusters": [], "unanchored": [], "too_short": [], "stats": {}})

    benign_html = _render(BENIGN)
    hostile_html = _render(HOSTILE)
    assert_inert_and_literal(benign_html, hostile_html)


def test_a_hostile_slug_passed_straight_to_judged_tag_renders_inert():
    """`_def_id` concatenates a run slug into an id/`data-def` attribute;
    `ratify_screen` sanitizes the slug it passes in (`_safe_slug`), but
    `judged_tag` is a public helper that takes `def_slug` straight from ANY
    caller, so calling it directly with an unsanitized slug reaches
    `_def_id` on its own.

    So `_def_id` applies `_safe_slug` itself: the slug is SANITIZED, not
    escaped, so the hostile text never survives as a literal string --
    this pin checks INERT only."""
    benign_html = report.judged_tag(def_slug=BENIGN)
    hostile_html = report.judged_tag(def_slug=HOSTILE_SLUG)
    assert_inert(benign_html, hostile_html)


# ===========================================================================
# ambitgraph/shell.py -- the Cockpit shell
# ===========================================================================

def test_a_hostile_carried_ruling_count_renders_as_text_on_the_audits_ratify_screen():
    """`carried.get("ratified", 0) + carried.get("disputed", 0)` renders
    raw in the "N of your rulings carried over" note (shell.py:3970). Both
    fields must be strings for `+` to concatenate rather than raise, which
    is exactly how a hand-edited ratified_map.json could smuggle text
    through this arithmetic."""

    def _render(carried_value):
        run = run_fixture(ratified={"stats": {"ratification": {"carried": {
            "ratified": carried_value, "disputed": ""}}}})
        return shell._audits_ratify([run])

    benign_html = _render(BENIGN)
    hostile_html = _render(HOSTILE)
    assert_inert_and_literal(benign_html, hostile_html)


def test_a_hostile_inbound_count_renders_as_text_on_a_library_wired_pill():
    """`_unlinked_verdict`'s inbound count is only ever checked for
    truthiness (`if n:`), never for being a number, before it reaches the
    "wired - N inbound" pill (shell.py:4580)."""

    def _render(inbound_value):
        run = lib_run("run-x", files=[sym_file("a/one.py")],
                     edges_kw={"inbound": {"a/one.py": inbound_value},
                              "parsed": ["*.py"]})
        return shell.build_shell([run], None, [], [])

    benign_html = _render(BENIGN)
    hostile_html = _render(HOSTILE)
    assert_inert_and_literal(benign_html, hostile_html)


def test_a_hostile_other_run_totals_render_as_text_on_the_library_other_scans_block():
    """A scan this run superseded is summarised by its own totals,
    rendered raw: files/symbols counts (shell.py:4922, 4923)."""

    def _render(totals_value):
        other_runs = [{"name": "run-y",
                      "symbols": {"totals": {"files": totals_value,
                                             "symbols": totals_value,
                                             "generated_at": "2026-01-01"}}}]
        return shell._library_other_panel(other_runs, successor_of={})

    benign_html = _render(BENIGN)
    hostile_html = _render(HOSTILE)
    assert_inert_and_literal(benign_html, hostile_html)


def test_a_hostile_glyph_token_renders_inert_in_the_icon_svg():
    """`_icon`'s token is normally constrained by portal.py's glyph
    allowlist before it ever reaches here; called directly, the SINK alone
    carries it raw into `href="#{token}"` (shell.py:175)."""
    benign_html = shell._icon(BENIGN)
    hostile_html = shell._icon(HOSTILE)
    assert_inert_and_literal(benign_html, hostile_html)


def test_a_hostile_screen_target_renders_as_text_on_a_portal_nav_tile():
    """A portal tile's screen `target` is normally constrained by
    portal.py's SCREEN_TARGETS allowlist before a tile is ever handed to
    the renderer; called directly, the SINK alone carries it raw into
    `href="#/{target}"` (shell.py:5164)."""

    def _render(target_value):
        tile = {"target": target_value, "label": "a label"}
        return shell._portal_screen_jump_html(
            tile, runs=[], library=[], tasks=[], budget=None)

    benign_html = _render(BENIGN)
    hostile_html = _render(HOSTILE)
    assert_inert_and_literal(benign_html, hostile_html)


def test_a_javascript_url_portal_link_tile_never_renders_a_javascript_href():
    """A portal link tile's href is normally refused at load time
    (portal.py's `_check_href`) when its scheme is not in the allowlist;
    called directly, `esc()` alone does not stop a `javascript:` scheme
    from reaching `href="..."` (shell.py:5190) -- escaping punctuation
    never validates a URL's scheme. `safe_href` at that sink refuses the
    link outright and renders an empty href, so this pin
    checks the resolved scheme rather than a literal match."""
    tile = {"href": HOSTILE_URL, "label": "a label"}
    hostile_html = shell._portal_link_jump_html(tile)
    hostile_shape = parse_fragment(hostile_html)
    assert "javascript" not in hostile_shape.url_schemes, (
        "a javascript: URL reached a rendered href attribute")


def test_a_hostile_urcode_run_dir_renders_as_text_on_the_urcode_absence_screen():
    """`u.get("run_dir")` is read straight from a hand-built dict and
    rendered raw into the "results files ... are not beside it" sentence
    (shell.py:7211); urcode.py's folder-name regex only ever matters when
    picking a run dir off disk, never inside this function."""

    def _render(run_dir_value):
        run_without_results = {"root": "", "run_dir": run_dir_value,
                               "stamp": ""}
        return shell._urcode_screen(run_without_results)

    benign_html = _render(BENIGN)
    hostile_html = _render(HOSTILE)
    assert_inert_and_literal(benign_html, hostile_html)


def test_a_hostile_refresh_seconds_renders_as_text_on_the_shell_meta_refresh():
    """`portal.refresh_seconds` is rendered raw into `<meta
    http-equiv="refresh" content="...">` (shell.py:7727); portal.py's
    bounded-int check runs only inside `load_portal`, which reads a JSON
    file -- constructing a `PortalConfig` directly skips it entirely, the
    same way a future caller that builds one in memory would."""

    def _render(refresh_seconds_value):
        portal_config = portal_module.PortalConfig(
            v=1, title="Home", sub=None,
            refresh_seconds=refresh_seconds_value)
        return shell.build_shell([run_fixture()], None, [], [],
                                 portal=portal_config)

    benign_html = _render(BENIGN)
    hostile_html = _render(HOSTILE)
    assert_inert_and_literal(benign_html, hostile_html)


# ===========================================================================
# ambitgraph/merge.py -- the safe-merge report
# ===========================================================================

def test_a_hostile_cluster_size_and_similarity_render_as_text_on_a_safe_merge_report():
    """A duplicate cluster's `size` and `mean_similarity` render raw in
    the report's opening sentence (merge.py:4204, 4205)."""

    def _render(cluster_value):
        cluster = {"id": "dup001", "size": cluster_value,
                  "mean_similarity": cluster_value}
        plan = {"shared_module": "pkg.shared",
               "members": [{"file": "pkg/a.py", "name": "fn"}]}
        record = {"agreement": "the copies agree"}
        steps = [{"n": 1, "title": "tests pin today's behavior",
                 "evidence": "2 tests collected", "status": "pass"}]
        return merge_module.build_merge_report(
            cluster, plan, record, steps,
            diff_text="--- a/pkg/a.py\n+++ b/pkg/a.py", ratified=True)

    benign_html = _render(BENIGN)
    hostile_html = _render(HOSTILE)
    assert_inert_and_literal(benign_html, hostile_html)


# ===========================================================================
# ambitgraph/omniscient_next/__init__.py -- the AMBIT_DATA script payload
# ===========================================================================

def _ambit_data_payload_text(html_text: str) -> str:
    """Pull out the raw text between `window.AMBIT_DATA = ` and the
    closing `;</script>` of the next-screen embed's data script."""
    match = re.search(r"window\.AMBIT_DATA = (.*?);</script>", html_text,
                      re.S)
    assert match, "AMBIT_DATA script tag not found in the rendered screen"
    return match.group(1)


def test_a_hostile_scanned_folder_name_is_fully_neutral_in_the_ambit_data_script(
        tmp_path):
    """A payload that only replaced "</" with its JSON escape would let a
    folder name holding an HTML comment opener ("<!--") through raw: it has
    no "</" in it at all, and could reopen markup parsing inside the script
    element. omniscient_next/__init__.py writes the payload through
    `script_json` (ambitgraph/html_safe.py), which escapes every "<"."""
    run_dir = tmp_path / "run-20260909T120000Z"
    results_dir = run_dir / "results"
    results_dir.mkdir(parents=True)
    (run_dir / "scan.json").write_text(json.dumps({"repo": "C:/x"}),
                                       encoding="utf-8")
    (results_dir / "edges.json").write_text(json.dumps(EDGES_FIXTURE),
                                            encoding="utf-8")
    # the hostile file lives inside a folder named with the HTML comment
    # opener -- "f" (the folder) is exactly the scanned name under test
    hostile_file = dict(SYMBOLS_FIXTURE["files"][0])
    hostile_file["uid"] = HOSTILE_SCAN_NAME + "/one.py"
    symbols_with_hostile_folder = dict(
        SYMBOLS_FIXTURE, files=SYMBOLS_FIXTURE["files"] + [hostile_file])
    (results_dir / "symbols.json").write_text(
        json.dumps(symbols_with_hostile_folder), encoding="utf-8")

    screen_html = omniscient_next.render_screen(str(run_dir))
    payload_text = _ambit_data_payload_text(screen_html)
    assert "<" not in payload_text, (
        "the AMBIT_DATA payload still carries a raw '<' -- "
        f"payload was {payload_text!r}")
    payload_data = json.loads(payload_text)
    folder_names = {node["f"] for node in payload_data["nodes"]}
    assert HOSTILE_SCAN_NAME in folder_names, (
        "the hostile folder name must arrive in AMBIT_DATA as its exact "
        "literal text, never pre-escaped")
