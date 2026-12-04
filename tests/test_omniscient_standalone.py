"""The standalone preview page — the NEXT screen as its own page, one
self-contained HTML file with no cockpit around it, which the preview
serve hands to a browser as-is.

The pins:
  * the page is the NEXT screen and NOTHING ELSE — a census of cockpit
    chrome that must not leak (rail, other screens, trust banner, the
    open-first hook).
  * ONE token source: exactly the design_tokens blocks, one :root.
  * the theme switch is THE SAME CONTROL as the cockpit's — markup and
    boot script imported from one shared source, never retyped, and
    the cockpit keeps using that source (an extraction that forks is
    two controls wearing one class name).
  * honest absence: a dataless run renders a message naming what is
    missing, never a crash and never an empty canvas.
  * the footer stamps the engine module's own directory and the sha of
    the tree it renders from (an installed copy stamps no-git) — the
    reader verifies provenance from the page, against a string only
    the implementation carries.
"""
import re
from pathlib import Path

from ambitgraph import design_tokens as dt
from ambitgraph import shell as _shell
from ambitgraph.omniscient_next import standalone as st

from test_shell_urcode_next import _root


def _page(tmp_path, results=True):
    root = _root(tmp_path, results=results)
    run = next(root.glob("run-*"))
    return st.standalone_page(str(run), title="Next screen preview")


def test_the_page_is_the_next_screen_and_nothing_else(tmp_path):
    html = _page(tmp_path)
    assert 'class="cp-next-shell"' in html
    for piece in ("sh-top", "pane-whole", "pane-graph", "pane-library"):
        assert piece in html, f"next-screen piece missing: {piece}"
    for dead in ("cp-tb-rail", 'data-screen="action-items"', "cp-hero",
                 'class="trust"', "CP_OPEN_FIRST", "cp-jump"):
        assert dead not in html, f"cockpit chrome leaked: {dead}"


def test_one_token_source_one_root(tmp_path):
    html = _page(tmp_path)
    assert html.count(":root {") == 1, "exactly one root token block"
    assert dt.css_root(dt.DARK) in html, "the dark root, verbatim"
    assert dt.css_light_override() in html, "the light override, verbatim"
    assert dt.css_next_embed() in html, "the scoped embed tokens, verbatim"


def test_the_switch_and_boot_are_the_shared_control(tmp_path):
    html = _page(tmp_path)
    assert _shell.THEME_SWITCH_HTML in html, \
        "the switch markup comes from the one shared source"
    assert _shell.THEME_BOOT_JS in html, \
        "the pre-paint boot comes from the one shared source"
    assert html.count("ambit-cp-theme") >= 2, \
        "boot and handler share the one storage key"
    assert _shell.THEME_SWITCH_CSS in html, \
        "the switch's look comes from the one shared source too"
    src = Path(_shell.__file__).read_text(encoding="utf-8")
    assert src.count("THEME_SWITCH_HTML") >= 2, \
        "the cockpit no longer uses the shared switch — a fork, not an " \
        "extraction"
    assert src.count("THEME_BOOT_JS") >= 2, "same, for the boot script"
    assert src.count("THEME_SWITCH_CSS") >= 2, "same, for the styles"


def test_the_page_chrome_speaks_the_root_token_vocabulary():
    """The strip and footer live OUTSIDE .cp-next-shell, where only the
    root tokens exist — an embed-scoped var there silently resolves to
    nothing and the chrome renders on the browser's white."""
    for name in ("--void", "--panel", "--inset", "--muted", "--line2",
                 "--gold", "--sans", "--mono"):
        assert name not in st._PAGE_CSS, \
            f"embed-scoped token {name} used outside the shell scope"


def test_the_page_builder_run_on_its_own_makes_the_folder_of_its_page(tmp_path, capsys):
    """Run as a command with an --out path whose folders do not exist yet, the builder makes
    them and writes the page there, where it stopped with a traceback before writing anything."""
    page = tmp_path / "not" / "made" / "yet" / "page.html"
    assert st.main(["--run", str(tmp_path / "nowhere"), "--out", str(page)]) == 0
    assert "No scan results" in page.read_text(encoding="utf-8")
    assert capsys.readouterr().out.startswith("preview written: ")


def test_honest_absence(tmp_path):
    html = st.standalone_page(str(tmp_path / "nowhere"), title="x")
    # the MARKUP form, not the bare substring: the stylesheet carries
    # .cp-next-shell selectors on every page, absence included
    assert '<div class="cp-next-shell">' not in html
    assert "No scan results" in html, \
        "absence names what is missing, never an empty canvas"


def test_the_exported_file_says_which_affordances_need_a_server(tmp_path):
    """The export must say, where the reader looks, which controls need
    a running process and which work from the file — and the sentence
    belongs ONLY to a page written as a file: on a SERVED page it would
    describe a state the reader is not in, so the caller that writes
    the file asks for it explicitly (as_export), never by default.
    Today every control runs from the embedded payload; server_notes is
    where a future server-only affordance declares itself — a dead
    control is worse than an absent one, and so is a false limitation."""
    root = _root(tmp_path, results=True)
    run = next(root.glob("run-*"))
    served = st.standalone_page(str(run), title="x")
    assert "works from this file" not in served, \
        "the served shape carries no file-sentence at all"
    exported = st.standalone_page(str(run), title="x", as_export=True)
    assert ("Saved as a file — every control on this page works from "
            "this file; nothing needs a running server") in exported
    noted = st.standalone_page(str(run), title="x", as_export=True,
                               server_notes=["live re-scan (widen)"])
    assert "needs a running" in noted
    assert "live re-scan (widen)" in noted
    assert "works from this file" in noted, \
        "the with-server page still says what works offline"


def test_the_footer_names_the_product_and_version_and_never_a_path(tmp_path):
    """The footer says what drew the page: the product and its version, and
    the source commit when the page was drawn from a checkout that tracks
    this module.

    It never names a directory. The page is a file people send on, so a
    folder in its footer hands a stranger the username and install layout of
    whoever made it -- on an installed copy that folder sits under the
    person's own home. It also never prints a placeholder word for a missing
    commit: an installed copy simply names its version, which is the honest
    and complete answer there.

    Run from this checkout, where the module is tracked, so the commit form
    is the one that must appear."""
    import ambitgraph
    import ambitgraph.omniscient_next as onx
    html = _page(tmp_path)
    moddir = Path(onx.__file__).resolve().parent
    assert "ambitgraph " + ambitgraph.__version__ in html, \
        "the footer does not name the product and its version"
    for form in (moddir.as_posix(), str(moddir)):
        assert form not in html, "the footer names a directory: " + form
    assert "no-git" not in html
    assert re.search(r"ambitgraph \S+ · rendered from [0-9a-f]{7,40}", html), \
        "drawn from a checkout that tracks this module, yet no commit is named"


def test_a_machine_without_git_still_draws_the_whole_page(tmp_path, monkeypatch):
    """Most machines the product is installed on have no git at all. The
    stamp asks git a question, and if asking raises, nothing catches it
    upstream: the page builder exits, the map command reports it could not
    draw the page, and the person gets no map whatsoever.

    Git is made unavailable by replacing the process launcher the stamp
    uses with one that raises exactly what a missing program raises. The
    replacement is process-wide for this test's duration, which is harmless
    here because drawing the page starts no other process. The page must
    still be drawn whole, and its footer must name the product and version
    and nothing else -- there is no commit to name without git.

    This is the only check that can see this failure: every machine the
    suite runs on has git installed, so no run of the installed package on
    such a machine can reproduce it."""
    import ambitgraph
    from ambitgraph.omniscient_next import standalone as sp

    def no_git(*args, **kwargs):
        raise FileNotFoundError("git")

    monkeypatch.setattr(sp.subprocess, "run", no_git)
    html = _page(tmp_path)
    assert html.rstrip().endswith("</html>"), "the page was not drawn whole"
    footer = re.search(r'<div class="pv-foot">(.*?)</div>', html)
    assert footer, "the page has no footer"
    assert footer.group(1) == "ambitgraph " + ambitgraph.__version__


def test_a_commit_is_named_only_for_a_file_its_own_tree_tracks(tmp_path):
    """A commit is provenance only when it belongs to the tree that holds
    this file. Asking git from the module's folder answers with whatever
    repository encloses it -- and the most common place to install a package
    is a virtual environment inside the person's own project, where that
    answer is THEIR project's commit, stamped as if it had drawn the page.

    So the question asked is whether this very file is tracked there. Three
    places, each a real layout: a repository that tracks the file names its
    commit; a file sitting untracked inside some other repository (the
    environment-inside-a-project case) names none; a file outside any
    repository names none."""
    import subprocess
    from ambitgraph.omniscient_next import standalone as sp

    def git(*args, cwd):
        subprocess.run(["git", "-c", "user.email=t@example.invalid",
                        "-c", "user.name=t", *args],
                       cwd=str(cwd), check=True, capture_output=True)

    repo = tmp_path / "repo"
    repo.mkdir()
    git("init", "-q", cwd=repo)
    (repo / "standalone.py").write_text("x = 1\n", encoding="utf-8")
    git("add", "standalone.py", cwd=repo)
    git("commit", "-q", "-m", "a tracked file", cwd=repo)
    tracked = sp._tracked_sha(repo, "standalone.py")
    assert tracked and re.fullmatch(r"[0-9a-f]{7,40}", tracked), \
        "a tracked file in its own repository names no commit"

    installed = repo / ".venv" / "site-packages" / "omniscient_next"
    installed.mkdir(parents=True)
    (installed / "standalone.py").write_text("x = 1\n", encoding="utf-8")
    assert sp._tracked_sha(installed, "standalone.py") is None, \
        "an installed copy inside someone's project was stamped with their commit"

    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "standalone.py").write_text("x = 1\n", encoding="utf-8")
    probe = subprocess.run(["git", "rev-parse", "--git-dir"], cwd=str(outside),
                           capture_output=True, text=True)
    assert probe.returncode != 0, "this folder is inside a repository after all"
    assert sp._tracked_sha(outside, "standalone.py") is None
