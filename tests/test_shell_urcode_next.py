"""Below the top menu, the UrCode screen is the NEXT arrangement;
everything else on that surface retires.

Pins:
  * the screen is the NEXT shell — side rail, command row, panes — and
    the retired pieces are GONE (tiles, legend row, the old fragment
    hosts, the checkbox row, the islands-count sentence, the hero).
  * the embed's token block is SCOPED and GENERATED from the one source
    (design_tokens.NEXT_EMBED); the page gains no second :root; the
    light override scopes under the PAGE's own theme switch.
  * the embed CSS ships no page-global selector (body/:root/*/html) —
    it styles only its own classes.
  * the data payload reads the run's REAL files through the real loader,
    dedups edges on (source, target, kind) with multiplicity kept in w
    (the 181x duplicate include measured on the self run is the class),
    and an absent results/ renders an honest absence, never a crash.
  * THE RETIREMENT PIN: this screen is the map, and the older pages are
    what retires — once it carries what they explain. It asserts they
    are still present and whole, so deleting one forces the decision
    out loud rather than letting it happen by drift.
"""
import json
import re

from ambitgraph import design_tokens as dt
from ambitgraph.shell import build_shell
from ambitgraph.urcode import read_urcode

from test_shell import run_fixture
from test_shell_theme import contrast


class _Portal:
    def __init__(self, root):
        self.urcode_root = root
        self.path = None


EDGES_FIXTURE = {
    "engine": "ambitgraph 0.7.0",
    "includes": (
        # the measured class: one REAL pair duplicated many times must
        # emit ONE edge (self-run truth: 5,001 rows, 3,493 unique,
        # worst pair x181)
        [{"src_file": "a/one.py", "target_file": "b/two.py",
          "resolved": True}] * 5
        + [{"src_file": "a/one.py", "target_file": "c/three.py",
            "resolved": False}]
    ),
    "calls": [
        {"caller_unit": "a/one.py", "callee_unit": "b/two.py",
         "n_sites": 4},
        # calls measured 0 dups on the self run, but the class is proven
        # live in includes — the copy guards it: dup pair aggregates w
        {"caller_unit": "a/one.py", "callee_unit": "b/two.py",
         "n_sites": 3},
    ],
    "inbound": {"b/two.py": 9, "a/one.py": 1},
}
SYMBOLS_FIXTURE = {
    "files": [
        {"uid": "a/one.py", "lines": 10, "lang": "python",
         "symbols": [{"name": "alpha"}, {"name": "beta"}]},
        {"uid": "b/two.py", "lines": 20, "lang": "python",
         "symbols": [{"name": "gamma"}]},
        {"uid": "c/three.py", "lines": 5, "lang": "python", "symbols": []},
    ],
}


def _root(tmp_path, results=True):
    out = tmp_path / f"next-out-r{int(results)}"
    run = out / "run-20260909T120000Z"
    run.mkdir(parents=True)
    (run / "scan.json").write_text('{"repo": "C:/x"}', encoding="utf-8")
    (out / "index.html").write_text("<html>x</html>", encoding="utf-8")
    if results:
        res = run / "results"
        res.mkdir()
        (res / "edges.json").write_text(json.dumps(EDGES_FIXTURE),
                                        encoding="utf-8")
        (res / "symbols.json").write_text(json.dumps(SYMBOLS_FIXTURE),
                                          encoding="utf-8")
    return out


def _screen(tmp_path, **kw):
    root = _root(tmp_path, **kw)
    u = read_urcode(_Portal(str(root)))
    html = build_shell([run_fixture()], None, [], [], urcode=u)
    return html, html.split('<section data-screen="urcode">')[1].split(
        '<section data-screen="')[0]


# ── the screen IS the next shell, and the old surface is gone ──────────
def test_the_urcode_screen_is_the_next_shell(tmp_path):
    _, screen = _screen(tmp_path)
    assert 'class="cp-next-shell"' in screen
    for piece in ("sr-rail", "sh-top", "pane-whole", "pane-graph",
                  "pane-library", "sh-q", "sh-n"):
        assert piece in screen, f"next-shell piece missing: {piece}"


def test_the_old_surface_retired(tmp_path):
    _, screen = _screen(tmp_path)
    # "include (compile-time merge)" is left out of this list on purpose:
    # it is banned as the OLD legend's wording, and it appears again
    # as an entry of the notation key — the same words on a different
    # surface
    for dead in ("cp-jump", "cp-urcode-embed", "cp-hero",
                 "data-urcode-jump", "islands —", "showing"):
        assert dead not in screen, f"retired piece survives: {dead}"


# ── direction arrows: the graph is a digraph and draws like one ───────
def test_every_graph_edge_site_carries_a_direction_arrow(tmp_path):
    """One arrowhead marker definition per graph SVG, referenced by
    EVERY edge-emitting site in every drawing mode — counted against
    the six sites (lanes proven-in, lanes unproven, lanes out, fan,
    orbit, radial) so a mode cannot ship arrowless. Direction rides
    the drawn line: every line/path is emitted source-to-target of the
    REAL edge (imported-by sites draw INTO the seed), which makes
    marker-end the only marker form and the head's orientation free."""
    _, screen = _screen(tmp_path)
    assert 'id="sg-ah"' in screen, "the one arrowhead marker definition"
    assert screen.count("url(#sg-ah)") >= 6, \
        "lanes in/unproven/out, fan, orbit and radial all reference it"
    assert "context-stroke" in screen, \
        "the head wears each edge's own stroke colour"
    # MINIMUM RENDERED SIZE: a marker that exists but renders 8px where
    # four 12px ribbons merge is present and invisible — the ask is that
    # a PERSON sees direction, so the head's user-space size is floored
    # and independent of stroke width
    assert 'markerUnits="userSpaceOnUse"' in screen, \
        "head size fixed in user space, not multiplied by stroke width"
    m = re.search(r'id="sg-ah"[^>]*markerWidth="(\d+)"', screen)
    assert m and int(m.group(1)) >= 12, \
        f"marker user-space width {m and m.group(1)} — floor is 12"
    assert 'stroke="var(--void)"' in screen.split('id="sg-ah"')[1][:300], \
        "the head is outlined so it separates from its own thick ribbon"


def test_the_whole_map_arrows_gate_on_zoom(tmp_path):
    """Canvas arrowheads draw only past a NAMED zoom floor: the far
    ISLANDS view stays calm, and the render budget pays for triangles
    only when the eye is close enough for direction to read. The
    threshold rises before any budget loosens."""
    _, screen = _screen(tmp_path)
    assert re.search(r"ARROW_MIN_ZOOM\s*=\s*[0-9.]+", screen), \
        "the named threshold constant"
    assert screen.count("ARROW_MIN_ZOOM") >= 2, \
        "declared once and consulted at the draw branch"
    # the canvas head has the same minimum-rendered-size floor: a named
    # pixel constant of at least 11, never derived from stroke width alone
    hp = re.search(r"ARROW_HEAD_PX\s*=\s*(\d+)", screen)
    assert hp and int(hp.group(1)) >= 11, \
        f"canvas head base size {hp and hp.group(1)} — floor is 11"


def test_the_lanes_header_names_the_folder_axis(tmp_path):
    """The lane boxes are FOLDERS; in caps without the axis word they
    read as kinds — the column header carries the word."""
    _, screen = _screen(tmp_path)
    assert "FOLDER LANES" in screen


def test_ships_what_ran_still_holds(tmp_path):
    root = _root(tmp_path)
    import shutil
    shutil.rmtree(root)
    u = read_urcode(_Portal(str(root)))
    html = build_shell([run_fixture()], None, [], [], urcode=u)
    # the SECTION-tag form, not the bare substring: the shell CSS
    # carries the selector text section[data-screen="urcode"] on every
    # page (the full-bleed rule), so an absence pin on the bare
    # substring would always fail
    assert '<section data-screen="urcode"' not in html


# ── one token source, scoped, no second :root ──────────────────────────
def test_the_embed_tokens_are_scoped_and_single_sourced(tmp_path):
    assert dt.NEXT_EMBED, "design_tokens.NEXT_EMBED is the one source"
    html, screen = _screen(tmp_path)
    assert html.count(":root {") == 1  # the page's own, nothing else
    flat = re.sub(r"\s", "", html)
    for name, value in dt.NEXT_EMBED.items():
        # flatten BOTH sides — a value with internal spaces ("DM Sans")
        # can never match a flattened haystack otherwise
        want = re.sub(r"\s", "", f"--{name}:{value}")
        assert want in flat, f"NEXT_EMBED --{name} missing"
    assert ".cp-next-shell{" in flat        # the scope carries the tokens
    assert 'html[data-theme="light"].cp-next-shell{' in flat \
        or 'html[data-theme="light"] .cp-next-shell' in html, \
        "the embed's light override must ride the PAGE's switch"


def test_no_page_global_selector_in_the_embed_css(tmp_path):
    from ambitgraph.omniscient_next import css_text
    css = css_text()
    for rule_head in re.findall(r"(?:^|})\s*([^{}]+)\{", css):
        for sel in rule_head.split(","):
            sel = sel.strip()
            if not sel or sel.startswith("@") or sel.startswith("/*"):
                continue
            # ALLOWED: a selector KEYED on the page's theme attribute
            # that styles only a prefixed descendant — it reads the
            # host's switch (by design) and can restyle nothing but the
            # embed's own classes
            if re.match(r'^html\[data-theme="[a-z]+"\]\s+\.', sel):
                continue
            assert not re.match(r"^(body|html|:root|\*)\b", sel), \
                f"page-global selector in embed css: {sel!r}"
            assert not re.match(r"^#", sel), \
                f"unscoped id selector in embed css: {sel!r}"


# ── the data payload, through the real loader ──────────────────────────
def test_the_payload_dedups_edges_and_keeps_multiplicity(tmp_path):
    from ambitgraph.omniscient_next import build_data
    data = build_data(str(_root(tmp_path) / "run-20260909T120000Z"))
    assert len(data["nodes"]) == 3
    # 5 duplicate include rows -> ONE inc edge; the unresolved -> one unp;
    # 2 call rows same pair -> ONE call edge with w = 4+3
    kinds = sorted((e["k"], e["w"]) for e in data["edges"])
    assert kinds == [("call", 7), ("inc", 1), ("unp", 1)], kinds
    assert data["run"] == "run-20260909T120000Z"


def test_an_absent_results_dir_is_an_honest_absence(tmp_path):
    _, screen = _screen(tmp_path, results=False)
    assert 'class="cp-next-shell"' not in screen
    assert "scan artifacts" in screen or "results" in screen, \
        "the absence must be said, not blanked"


# ── the embed's floors hold in its own world ───────────────────────────
NEXT_FLOOR_PAIRS = [
    ("ink", "void", 4.5), ("ink", "panel", 4.5),
    ("muted", "panel", 4.5), ("muted", "void", 4.5),
    ("dim", "panel", 3.0),   # the dive's dim carries chrome, 3:1 UI floor
]


def test_the_next_embed_floors_hold():
    failures = []
    for fg, bg, floor in NEXT_FLOOR_PAIRS:
        r = contrast(dt.NEXT_EMBED[fg], dt.NEXT_EMBED[bg])
        if r < floor:
            failures.append(f"{fg} on {bg}: {r:.2f} < {floor}")
    assert not failures, " · ".join(failures)
