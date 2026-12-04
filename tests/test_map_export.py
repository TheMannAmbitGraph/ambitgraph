"""tests/test_map_export.py -- the static export
(the map command's static writer, the registry.py static-href section, the
objects.py/theme.py additive deltas, and the serve.render_once seam).
"""
import argparse
import json
import re
import shutil
import sys
from pathlib import Path

import pytest

from ambit_map import cli as mapcli
from ambitgraph import families as fam
from ambit_map import load
from ambit_map import orchestrate as orch
from ambit_map import registry as reg
from ambit_map import serve as srv

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _render_law as law  # noqa: E402
import _samples  # tests/_samples.py

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests" / "fixtures"
#: the map_repo family, its page samples under their page names
MAP_REPO = _samples.family("map_repo")
SUPABASE_REPO = FIXTURES / "supabase_repo"
FIXED_NOW = "2026-01-01T00:00:00Z"


# ===========================================================================
# session fixtures -- real engine runs
# ===========================================================================


@pytest.fixture(scope="session")
def _engine(tmp_path_factory):
    def run(repo, name):
        base = tmp_path_factory.mktemp("export_" + name)
        copy = base / "repo"
        shutil.copytree(repo, copy)
        out = base / "out"
        p = orch.plan(str(copy), out=str(out))
        result = orch.run_scan(p)
        return p, result
    return run


@pytest.fixture(scope="session")
def map_plan_result(_engine):
    return _engine(MAP_REPO, "map")


@pytest.fixture(scope="session")
def map_model(map_plan_result):
    return load.load_run(map_plan_result[1].run_dir)


@pytest.fixture(scope="session")
def map_dialects(map_plan_result, map_model):
    p, result = map_plan_result
    return orch.run_dialects(p, result, map_model)


@pytest.fixture(scope="session")
def supabase_plan_result(_engine):
    return _engine(SUPABASE_REPO, "supabase")


@pytest.fixture(scope="session")
def supabase_model(supabase_plan_result):
    return load.load_run(supabase_plan_result[1].run_dir)


@pytest.fixture(scope="session")
def supabase_dialects(supabase_plan_result, supabase_model):
    p, result = supabase_plan_result
    return orch.run_dialects(p, result, supabase_model)


@pytest.fixture(scope="session")
def zero_model(map_plan_result, tmp_path_factory):
    _p, result = map_plan_result
    dest = tmp_path_factory.mktemp("export_zero")
    run = dest / "run"
    shutil.copytree(result.run_dir, run)
    sp = run / "results" / "symbols.json"
    doc = json.loads(sp.read_text(encoding="utf-8"))
    doc["files"] = []
    sp.write_text(json.dumps(doc), encoding="utf-8")
    m = load.load_run(run)
    assert len(m.units) == 0
    return m


# ===========================================================================
# End-to-end --once
# ===========================================================================


def _one_shot(tmp_path):
    """Run the command the way a person does, once, over the fixture
    repository, and hand back the directory it wrote into."""
    repo = tmp_path / "repo"
    shutil.copytree(MAP_REPO, repo)
    out = tmp_path / "out"
    args = argparse.Namespace(repo=str(repo), port=0, out=str(out), config=None,
                              no_open=True, once=True)
    assert mapcli.cmd_map(args) == 0
    return out


def test_the_one_shot_map_writes_one_shareable_file(tmp_path):
    """What a person gets to keep and send on: a single page carrying the
    whole map, standing on its own with no directory of companions."""
    out = _one_shot(tmp_path)
    page = out / orch.PAGE_FILENAME
    assert page.is_file(), "the one page the command promises is not there"
    text = page.read_text(encoding="utf-8")
    assert text.lower().lstrip().startswith("<!doctype html>")
    assert len(text) > 1000, "the page is too small to be carrying a map"


def test_the_shareable_file_needs_no_server_to_open(tmp_path):
    """It is opened from a disk, often on someone else's machine, so it may
    not reach for anything that is not inside it -- neither a companion file
    beside it nor an address that only answers here.

    What counts as reaching is narrower than it first looks: a page is full
    of text that merely looks like a web address without ever being
    fetched. The namespace a drawing declares itself in is one -- an
    identifier that happens to be spelled as an address and that no browser
    has ever requested. Matching on the spelling would condemn a page that
    fetches nothing.

    So this asks what the page actually LOADS: stylesheets beside it, sources
    that are not carried inline, links to companion files, and addresses that
    only answer on the machine that made it. A link into the page's own
    contents is not a fetch and is left alone."""
    out = _one_shot(tmp_path)
    text = (out / orch.PAGE_FILENAME).read_text(encoding="utf-8")
    assert len(text) > 1000, "there is no page here to check"
    for address in ("127.0.0.1", "localhost"):
        assert address not in text, "the page calls " + address
    assert "<link" not in text.lower(), "the page loads a stylesheet beside it"
    for src in re.findall(r'src="([^"]*)"', text):
        assert src.startswith("data:"), "the page loads " + src
    for href in re.findall(r'href="([^"]*)"', text):
        assert href.startswith("#") or href.startswith("data:"), (
            "the page links to " + href)


def test_the_shareable_file_carries_no_path_from_the_machine_that_made_it(tmp_path, real_home):
    """The terminal tells a person to send this file to someone. So nothing in
    it may name a place on the machine that made it: not where the product is
    installed, not the folder that was mapped, not where the file was written,
    not the person's home. Any of those hands the recipient a username and a
    directory layout they were never meant to see.

    Each place is looked for in every spelling a page could carry it in --
    forward slashes, the platform's own separators, and the doubled
    backslashes of text embedded as data. And the checker is first shown a
    page with a path planted in it: a check that cannot find a path it was
    handed proves nothing when it then finds none.

    The home is looked for twice: the person's own (real_home, read before
    the suite pinned the home folders below its temp folder) and the one
    the product resolves while the test runs (Path.home())."""
    import ambitgraph.omniscient_next as onx
    out = _one_shot(tmp_path)
    text = (out / orch.PAGE_FILENAME).read_text(encoding="utf-8")
    places = (Path(onx.__file__).resolve().parent, tmp_path / "repo", out,
              real_home, Path.home())

    def paths_in(page):
        """Every spelling of every machine place that appears in the page."""
        found = []
        for place in places:
            # the three spellings: posix, native, and JSON-escaped native
            spellings = {place.as_posix(), str(place), json.dumps(str(place))[1:-1]}
            found.extend(s for s in spellings if s in page)
        return found

    for home in (real_home, Path.home()):
        planted = text + "<p>" + home.as_posix() + "</p>"
        assert paths_in(planted), "the checker cannot see a path planted in the page"
    assert paths_in(text) == [], "the saved map names a place on this machine"


def test_the_shareable_file_says_its_controls_work_from_the_file(tmp_path):
    """The honesty line, and it says the true thing: this page's controls run
    from the page itself. The sentence exists because a reader cannot tell by
    looking whether a control is live, and a wrong guess in either direction
    costs them -- believing a working search is dead means never trying it.

    The sentence belongs to the page's own builder, which pins its wording;
    what is checked here is that the file a person is handed actually carries
    it. Asking the builder for the file-shaped page is a request this side
    makes, and a request that stopped being made -- or a flag that quietly
    changed name -- would leave the file missing its one honest sentence with
    nothing else noticing. Only reading the produced file catches that, which
    is why this does not settle for inspecting the arguments that asked.

    It matches a fragment rather than the whole sentence, so the wording stays
    the builder's to improve; a rewording that drops the idea reddens this,
    which is the right direction for a line whose whole job is being true."""
    out = _one_shot(tmp_path)
    text = (out / orch.PAGE_FILENAME).read_text(encoding="utf-8").lower()
    assert "running server" in text, (
        "the file a person is handed never tells them its controls work")


def test_the_saved_file_carries_nothing_that_calls_home(tmp_path):
    """A saved map is opened from a disk, possibly months later and possibly
    by someone else. The script that keeps a running map alive belongs only
    to the copy a server hands out; in a file it would be calling an address
    that answers to nobody, on a machine that never asked."""
    out = _one_shot(tmp_path)
    text = (out / orch.PAGE_FILENAME).read_text(encoding="utf-8")
    assert len(text) > 1000, "there is no page here to check"
    assert "/ping" not in text, "the saved file calls the map it came from"
    assert "setInterval" not in text, "the saved file runs a timer"


def test_the_served_page_says_it_is_being_read_and_says_it_once(tmp_path):
    """The other half of the same split: what a server hands out does carry
    it, exactly once, however the page it wraps is shaped."""
    page = "<!doctype html><html><body><p>a map</p></body></html>"
    served = srv.with_keepalive(page)
    assert served.count("setInterval") == 1
    assert served.count("/ping") == 1
    assert served.index("setInterval") < served.index("</body>")
    assert "a map" in served, "wrapping the page lost the page"


def test_the_keepalive_asks_the_one_route_that_does_not_reread_the_tree(tmp_path):
    """An open page says it is still being read by asking for the route that
    answers without re-reading anything. Pointed at a route that rescans, a
    tab left open would have the map rebuilding the repository all day --
    the feature would cost more than the thing it saves."""
    served = srv.with_keepalive("<html><body></body></html>")
    assert "'/ping'" in served, "the keepalive asks for something else"
    for rereads in ("/library", "/graph", "/search", "/unit", "/"):
        assert "'" + rereads + "'" not in served.replace("'/ping'", ""), (
            "the keepalive asks for " + rereads)


def test_the_two_idle_spans_are_two_names_and_mean_two_things(tmp_path):
    """One span is the product's: how long a map the command started waits
    with nobody looking. The other is what the serving library falls back to
    for a caller that threads nothing, which is never.

    They are allowed to differ and they do. What is not allowed is sharing a
    name, because two values under one name reads as one value with a bug --
    and the reader who finds them has no way to tell which was intended."""
    from ambit_map import daemon
    assert daemon.PRODUCT_IDLE_MINUTES > 0, "a started map never stops itself"
    assert srv.DEFAULT_IDLE_MINUTES == 0, "the library arms a watchdog unasked"
    assert not hasattr(daemon, "DEFAULT_IDLE_MINUTES"), (
        "the old shared name is back, and with it the trap")


def test_the_terminal_says_the_map_stops_on_its_own(tmp_path):
    """A thing that runs in the background says how it ends. Unsaid, the only
    way to learn a map stops itself is to lose one, and the only way to learn
    it does not is to find it still running days later."""
    from ambit_map import daemon, registry as r
    assert daemon.PRODUCT_IDLE_MINUTES > 0, (
        "the map never stops itself, so the line below would be a lie")
    line = r.DAEMON_OPEN.format(url="http://127.0.0.1:1/", repo="repo",
                                cmd="ambit map",
                                minutes=daemon.PRODUCT_IDLE_MINUTES,
                                minute_word="minutes", out="")
    assert "stops on its own" in line
    assert str(daemon.PRODUCT_IDLE_MINUTES) in line, (
        "the line does not say how long")
    assert "--stop" in line, "the line no longer says how to stop it now"


def test_the_one_shot_terminal_line_promises_only_the_file_it_wrote(tmp_path,
                                                                     capsys):
    """The words printed after a one-shot run are a promise about what is now
    on the person's disk. Naming a companion file that was never written sends
    them looking for something that is not there, and the first thing they do
    with a map is open it."""
    _one_shot(tmp_path)
    printed = capsys.readouterr().out
    assert printed.strip(), "nothing was printed, so this proves nothing"
    assert orch.PAGE_FILENAME in printed, "the one file written is not named"
    for absent in ("static export", "index.html"):
        assert absent not in printed, "the line promises " + absent


def test_the_one_shot_terminal_line_does_not_send_a_reader_away_for_controls_that_work(
        tmp_path, capsys):
    """Telling someone a control needs a running map, when that control works
    in the file they already have, costs them the feature entirely: they will
    not try it. The same honesty the page owes about itself, the terminal owes
    about the page."""
    _one_shot(tmp_path)
    printed = capsys.readouterr().out.lower()
    assert printed.strip(), "nothing was printed, so this proves nothing"
    for sent_away in ("need the served map", "run without --once"):
        assert sent_away not in printed, "the line still sends them away"


# ===========================================================================
# export_slug properties
# ===========================================================================


def test_export_slug_matches_the_filesystem_safe_pattern():
    for kind, key in (("unit", "middleware.ts"), ("unit", "app/[locale]/page.tsx"),
                       ("table", "messages"), ("graph", "t:messages"),
                       ("unit", "a" * 300 + ".ts")):
        slug = reg.export_slug(kind, key)
        assert re.fullmatch(r"[A-Za-z0-9._-]+", slug), slug
        assert not slug.endswith("."), slug
        assert len(slug) <= 103, slug  # 96 + "-" + 6 hex


def test_export_slug_is_deterministic_across_two_calls():
    assert reg.export_slug("unit", "a/b.py") == reg.export_slug("unit", "a/b.py")


def test_export_slug_unit_and_table_with_same_bare_name_differ():
    assert reg.export_slug("unit", "messages") != reg.export_slug("table", "messages")


def test_export_slug_unique_over_every_uid_and_table_of_the_fixture(map_model, supabase_model):
    for model in (map_model, supabase_model):
        slugs = [reg.export_slug("unit", u) for u in model.units]
        slugs += [reg.export_slug("table", t) for t in model.tables]
        assert len(slugs) == len(set(slugs))


# ===========================================================================
# fam.KEYS is a bare, filename-safe vocabulary
# ===========================================================================


def test_family_keys_are_bare_lowercase_ascii():
    assert all(re.fullmatch(r"[a-z]+", k) for k in fam.KEYS)


# ===========================================================================
# graph.TABLE_PREFIX bound to registry.SEED_TABLE_PREFIX
# ===========================================================================


# ===========================================================================
# STATIC_EXPORT_FOOT / STATIC_EXPORT_GRAPH omissions
# ===========================================================================


# ===========================================================================
# export.page_rows is pure; write_export works against a fake
# route/render (export.py never imports serve)
# ===========================================================================


def test_rule_links_static_checks_anchors():
    """A bare `#nope` must not pass silently in static mode (as it would
    with no doc_ids check at all), and a legitimate cross-page anchor like
    `../unit/x.html#sym-y` must not be reported dead, as it would be if the
    fragment rode along into normpath instead of being split off first."""
    fs = frozenset(("unit/x.html", "library.html"))
    # bare "#nope" fails when doc_ids is given and does not contain it
    assert law.rule_links('<a href="#nope">', None, file_set=fs, depth=1,
                           doc_ids=frozenset()) != []
    # bare "#nope" is untouched (no anchor check) when doc_ids is omitted --
    # the shape a caller passing no doc_ids uses, unbroken
    assert law.rule_links('<a href="#nope">', None, file_set=fs, depth=1) == []
    # a legitimate cross-page anchor resolves cleanly with id_index
    id_index = {"unit/x.html": frozenset(("sym-y",))}
    assert law.rule_links('<a href="../unit/x.html#sym-y">', None, file_set=fs,
                           depth=1, id_index=id_index) == []
    # the same href with a fragment the target does NOT carry fails BY NAME
    bad_id_index = {"unit/x.html": frozenset()}
    got = law.rule_links('<a href="../unit/x.html#sym-y">', None, file_set=fs,
                          depth=1, id_index=bad_id_index)
    assert got != [] and "sym-y" in got[0]


# ===========================================================================
# Run-dir rotation is unchanged
# ===========================================================================


def test_run_dir_rotation_unchanged_across_two_once_runs(tmp_path):
    repo = tmp_path / "repo"
    shutil.copytree(MAP_REPO, repo)
    out = tmp_path / "out"
    for _ in range(2):
        args = argparse.Namespace(repo=str(repo), port=0, out=str(out), config=None,
                                   no_open=True, once=True)
        rc = mapcli.cmd_map(args)
        assert rc == 0
    run_dirs = [p for p in out.iterdir() if p.is_dir() and p.name.startswith(orch.RUN_PREFIX)]
    assert len(run_dirs) == orch.KEEP_RUNS
    assert (out / orch.PAGE_FILENAME).is_file()


# ===========================================================================
# The stale-file rule
# ===========================================================================


def test_hand_placed_files_survive_two_exports(tmp_path):
    """A person's own file in the output directory survives being mapped
    into, however many times.

    A mapper that cleared every page under its output's `library`, `unit`,
    `table` and `graph` directories before writing would destroy anything
    a person had put there under a name it recognised. Writing one page
    clears nothing, so this holds by the shape of the code rather than by
    a rule the code remembers to follow -- and it stays here as the guard
    that reddens if anything ever starts clearing a directory. It runs
    through the real command, twice, because once would not catch a cleaner
    that only runs when an output already exists."""
    repo = tmp_path / "repo"
    shutil.copytree(MAP_REPO, repo)
    out = tmp_path / "out"
    (out / "unit").mkdir(parents=True)
    (out / "unit" / "my-notes.html").write_text("mine", encoding="utf-8")
    (out / "library").mkdir(parents=True)
    (out / "library" / "mine.html").write_text("mine too", encoding="utf-8")

    for _ in range(2):
        args = argparse.Namespace(repo=str(repo), port=0, out=str(out), config=None,
                                   no_open=True, once=True)
        rc = mapcli.cmd_map(args)
        assert rc == 0
        assert (out / "unit" / "my-notes.html").read_text(encoding="utf-8") == "mine"
        assert (out / "library" / "mine.html").read_text(encoding="utf-8") == "mine too"


# ===========================================================================
# The absence law: an unset ContextVar leaves every rendered page
# byte-identical to a render with no static export
# ===========================================================================


# ===========================================================================
# static_href over every link shape it rewrites
# ===========================================================================


def _ctx(depth=1, slugs=frozenset()):
    return reg.StaticCtx(depth, slugs, "")


def test_static_href_graph_seed_resolves_to_own_graph_page_when_predrawn():
    slug = reg.export_slug("graph", "middleware.ts")
    ctx = _ctx(depth=1, slugs=frozenset((slug,)))
    assert reg.static_href("/graph?u=middleware.ts", ctx) == "../graph/" + slug + ".html"


def test_static_href_graph_seed_falls_back_to_unit_page_when_not_predrawn():
    ctx = _ctx(depth=1, slugs=frozenset())
    got = reg.static_href("/graph?u=middleware.ts", ctx)
    assert got == "../unit/" + reg.export_slug("unit", "middleware.ts") + ".html"


def test_static_href_table_seed_predrawn_and_fallback():
    key = reg.SEED_TABLE_PREFIX + "messages"
    slug = reg.export_slug("graph", key)
    ctx_yes = _ctx(depth=1, slugs=frozenset((slug,)))
    ctx_no = _ctx(depth=1, slugs=frozenset())
    assert reg.static_href("/graph?t=messages", ctx_yes) == "../graph/" + slug + ".html"
    assert reg.static_href("/graph?t=messages", ctx_no) == (
        "../table/" + reg.export_slug("table", "messages") + ".html")


def test_static_href_raises_on_unknown_shapes():
    ctx = _ctx()
    for bad in ("/nope", "/unit", "/graph?all=1&board=x#/library"):
        with pytest.raises(reg.StaticHrefUnknown):
            reg.static_href(bad, ctx)


def test_static_href_leaves_fragment_and_vscode_untouched():
    ctx = _ctx()
    assert reg.static_href("#sym-foo", ctx) == "#sym-foo"
    v = "vscode://file/C:/repo/a.py:1"
    assert reg.static_href(v, ctx) == v


# ===========================================================================
# graph_keys
# ===========================================================================


# ===========================================================================
# No anchor nested inside another anchor
# ===========================================================================


# ===========================================================================
# The search form in static mode
# ===========================================================================


# ===========================================================================
# The export footer appears exactly once per exported page, never
# on a served page
# ===========================================================================


# ===========================================================================
# The esc() invariant the whole-document rewrite depends on
# ===========================================================================


def test_hostile_text_carrying_href_quote_is_never_rewritten():
    # A repository-derived string containing literal `href="x"` bytes can
    # only ever reach a rendered document through registry.esc(), which
    # turns '"' into '&quot;' -- so the LITERAL byte sequence `href="`
    # never appears as page TEXT, only ever as a real attribute delimiter
    # the page's own emitters wrote. Pin the invariant directly.
    hostile = 'href="x"'
    escaped = reg.esc(hostile)
    assert 'href="' not in escaped
    assert "&quot;" in escaped


# ===========================================================================
# zero-unit model -- the omit-at-zero law reaches the export footer too
# ===========================================================================


# ===========================================================================
# Docs on disk
# ===========================================================================


def test_readme_names_the_command_a_friend_types():
    """The README is the friend's first page,
    and this pin follows the page: it asserts the four things the page
    gives a friend -- the install line, the command in the module form,
    the short form, and the stop instruction. The `--once` export layout
    (index.html, library.html, unit/, table/, graph/) is not asserted: the
    page does not describe it, and the page outranks a pin. Revert-red: delete the
    install line, the stop sentence, or either form of the command from
    README.md and the matching assertion below names the missing words."""
    src = (ROOT / "README.md").read_text(encoding="utf-8")
    for token in ("pip install ambitgraph",
                  "python -m ambitgraph map <folder>",
                  "ambit map <folder>",
                  "python -m ambitgraph map <folder> --stop"):
        assert token in src, token


def test_docs_ambit_map_enrich_still_exists_lf_no_temp_path():
    # The doc sits beside the package modules
    # (ROOT / "ambit_map" / "ambit-map-enrich.md"), the SAME
    # copy-beside shape ambitgraph/WALKTHROUGH.md already uses, so it ships
    # in the wheel via [tool.setuptools.package-data] and write_export can
    # copy it beside every --once export.
    p = ROOT / "ambit_map" / "ambit-map-enrich.md"
    raw = p.read_bytes()
    assert b"\r" not in raw
    text = raw.decode("utf-8")
    for pat in (r"[A-Za-z]:\\", "/Users/", "AppData", "/tmp", r"Temp\\"):
        assert not re.search(re.escape(pat) if pat in ("/Users/", "AppData", "/tmp") else pat, text)


USER_DOCUMENTS = ("README.md", "QUICKSTART.md", "DATA-FLOW.md", "ADDING-A-PACK.md",
                  "ambitgraph/WALKTHROUGH.md", "ambit_map/ambit-map-enrich.md",
                  "ambit_map/ambit-mapllm-contract.md")


def test_every_ratify_command_in_the_user_documents_names_its_rulings_file():
    # ambit ratify reads <scan>/rulings.json when --rulings is left out, a
    # file the Cockpit never writes there: its Ratify screen downloads the
    # rulings file to the browser's folder. So every ambit ratify command a
    # user document shows passes the downloaded file, and the map's enrich
    # page says where the screen is and quotes the file as it says to.
    commands = []
    for name in USER_DOCUMENTS:
        text = (ROOT / name).read_text(encoding="utf-8")
        commands += [(name, m.group(0))
                     for m in re.finditer(r"ambit ratify --scan[^`\n]*", text)]
    assert len(commands) >= 3, commands
    for name, command in commands:
        assert "--rulings " in command, (name, command)
    enrich = (ROOT / "ambit_map" / "ambit-map-enrich.md").read_text(encoding="utf-8")
    assert '`ambit cockpit --runs "<map folder>"`' in enrich
    assert '`ambit ratify --scan "<run-dir>" --rulings "<file>"`' in enrich


def test_docs_ambit_mapllm_contract_still_exists_lf_no_temp_path():
    # The SAME shape as test_docs_ambit_map_enrich_still_
    # exists_lf_no_temp_path just above, for the ingestion-contract
    # doc -- shipped beside the package modules, never a temp/absolute path
    # inside it. Revert-red: delete ambit_map/ambit-mapllm-contract.md, or
    # write a CRLF byte or an absolute path into it, and this fails.
    p = ROOT / "ambit_map" / "ambit-mapllm-contract.md"
    raw = p.read_bytes()
    assert b"\r" not in raw
    text = raw.decode("utf-8")
    for pat in (r"[A-Za-z]:\\", "/Users/", "AppData", "/tmp", r"Temp\\"):
        assert not re.search(re.escape(pat) if pat in ("/Users/", "AppData", "/tmp") else pat, text)
    assert "customer" not in text.lower()


def test_the_contract_doc_names_the_acceptance_lessons_section():
    """Running a real assistant against a real repository found ways a
    conforming extract/roles/suggest file can still mislead a reader
    while it parses cleanly. ambit-mapllm-contract.md carries a "What the
    acceptance of a real repository taught" section naming six of them
    for the assistant writing these files: `parent` is a verbatim anchor
    or empty (never prose, never an external framework's name), evidence
    carries conclusions never scratch reasoning, counts never live inside
    an anchor, "not in this file set" (or any claim about the file list's
    horizon) is banned prose, the stage count is repository-dependent, and
    the `suggest` queue is every unit the draft could not accept in bulk
    (four independent reasons, named as the engine names them in each
    entry's own `why` field — never a duplication report, and never just
    the assistant's own earlier hedging, since two of the four reasons
    ask a different question entirely).

    Each bullet is checked by its own headline AND a phrase from its
    BODY, never the headline alone -- a headline can survive while the
    paragraph under it is gutted or reworded until it no longer says what
    the headline claims, and a probe that only ever reads the bold lead
    would not notice. The opener's own exact wording is checked too --
    reverting "six ways ... or the run that produces it" back to "five
    ways a conforming file" changes nothing this test's OTHER assertions
    would catch, since none of them reads the opener paragraph.
    REVERT-RED: delete the section (or any one of its six bullets, or just
    the paragraph under a headline while leaving the headline itself, or
    just the opener sentence) and the matching assertion fails."""
    p = ROOT / "ambit_map" / "ambit-mapllm-contract.md"
    raw = p.read_bytes()
    assert b"\r" not in raw
    text = raw.decode("utf-8")

    assert "## Six ways a conforming file can still mislead" in text
    assert "six ways a conforming file — or the run that produces it — can still" in text
    for headline, body in (
        ("is a verbatim anchor, or the empty string — never prose, and never an external",
         "The external case IS the empty-string case; it is never spelled out in its own"),
        ("Evidence carries conclusions, never scratch reasoning or self-corrections.",
         "A reader who has to debug a train of thought"),
        ("Counts never go inside an anchor.",
         'folding it into the anchor text itself (`"helpers.py::shout (12 calls)"`) turns'),
        ('Never write "not in this file set," or any other claim about the file list\'s horizon.',
         "Worse, the harvester's own reduction keeps every evidence sentence"),
        ("The number of stages a run produces is repository-dependent",
         '`suggest` runs only when at least one unit could not be accepted'),
        ("queue is every unit the draft could not accept in bulk, and each entry's own",
         'independent checks fill the queue: `role == "unclear"` writes `"role unclear"`; '
         'otherwise a low'),
    ):
        assert headline in text, headline
        assert body in text, body

    for pat in (r"[A-Za-z]:\\", "/Users/", "AppData", "/tmp", r"Temp\\"):
        assert not re.search(re.escape(pat) if pat in ("/Users/", "AppData", "/tmp") else pat, text)
    assert "customer" not in text.lower()
    # The doc's register is British spelling throughout ("-ise", never
    # "-ize") -- a single American spelling slipping into a run of
    # otherwise-British prose is the kind of thing a reader notices and a
    # substring probe never would.
    assert "analyzed" not in text
    assert "analysed" in text


def test_pyproject_package_data_ships_the_mapllm_contract_doc():
    # PARSED, not a whole-file substring search: a substring check for
    # "ambit-mapllm-contract.md" matches a COMMENT naming the file two lines
    # above the real list just as readily as the list entry itself, so
    # deleting the real entry while leaving the comment in place would stay
    # green. tomllib (a real TOML parser, never a regex) reads the REAL
    # [tool.setuptools.package-data] structure, so only the actual list
    # entry can satisfy this. Revert-red: drop "ambit-mapllm-contract.md"
    # from the ambit_map list in pyproject.toml (even leaving every comment
    # untouched) and this fails.
    import tomllib
    cfg = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    ambit_map_data = cfg["tool"]["setuptools"]["package-data"]["ambit_map"]
    assert "ambit-mapllm-contract.md" in ambit_map_data


def _lane_keys():
    return {lane["key"] for lane in reg.GRAPH_LANES}


# ===========================================================================
# the absent branch: a page with no map to draw still travels
# ===========================================================================

def test_a_shareable_file_with_no_map_in_it_still_names_no_machine_path(tmp_path):
    """The empty page is a page that travels too, and it must name no place.

    A run directory with no results draws a sentence saying so instead of a
    map, and that sentence must not carry the directory's own path. The
    export flag reaches this branch exactly as it reaches the other, so a
    file exported before its scan finished would otherwise be a shareable
    file naming its maker's disk --
    the same fault as a map carrying its root, on the arm the map's own pins
    cannot see, because they all begin from a payload this branch never
    builds.

    The path is omitted rather than shortened. A run directory's name is
    derived from the scanned folder's own, so a basename still says
    something about the machine that made it, and it buys the reader of a
    shared file nothing they can act on: they cannot scan a folder they do
    not have. What the sentence owes them is what is wrong, which it says
    without naming any place at all.
    """
    from ambitgraph.omniscient_next import standalone
    empty = tmp_path / "empty-run"
    empty.mkdir()
    page = standalone.standalone_page(str(empty), title="t", as_export=True)
    for spelling in {empty.as_posix(), str(empty),
                     json.dumps(str(empty))[1:-1], tmp_path.as_posix()}:
        assert spelling not in page, (
            "an exported page with no map in it names a place on the machine "
            "that made it")


def test_a_served_page_with_no_map_in_it_still_says_which_run_is_empty(tmp_path):
    """The other arm, pinned apart for the same reason as the location's.

    A served page is read by someone sitting at the machine it describes, and
    the one useful thing an empty page can tell them is WHICH run directory
    came up empty -- they have that disk and can go and look. An edit that
    silenced the path on both arms would satisfy the pin above and take that
    away, so the two are asserted separately and the pair can only be
    satisfied by a page that tells each reader what their own situation
    needs.
    """
    from ambitgraph.omniscient_next import standalone
    empty = tmp_path / "empty-run"
    empty.mkdir()
    page = standalone.standalone_page(str(empty), title="t", as_export=False)
    assert str(empty) in page or empty.as_posix() in page, (
        "a served page with no map does not say which run directory is empty")

