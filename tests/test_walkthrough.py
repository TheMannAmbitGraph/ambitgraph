"""WALKTHROUGH.md is an OUTWARD artifact — a presenter performs it cold on a
discovery call, reading it while a stranger looks at the Cockpit. A sentence
that names a button the page does not have, or promises a number the screen
does not show, is a defect in a customer-facing surface, not a typo.

The Ratify bulk button carries a compose verb ("Compose the accept-all
rulings file"), not an action verb ("Accept all open ..."), BECAUSE readers
first-read the action verb as acting immediately (the reason is
cited at shell.py's accept-all block). A script not moved with it would
both name a button that does not exist and restate, in
a presenter's own mouth, exactly the misreading the compose verb avoids.

This file is the guard that closes that class. It re-tests nothing about the
Cockpit; it pins the SCRIPT to the rendered page, to the CLI's real
subcommands, and to the packaging that puts `ambit` on a stranger's PATH — so
the next label change cannot land without the script moving with it.
"""
import argparse
import html
import html as html_mod
import re
from pathlib import Path

import pytest

from ambitgraph.cli import build_parser, main
from ambitgraph.shell import build_shell

from test_shell import UNITS, run_fixture, u
from test_binding_changes import LIB

ROOT = Path(__file__).resolve().parents[1]
DOC = (ROOT / "ambitgraph" / "WALKTHROUGH.md").read_text(encoding="utf-8")


def page() -> str:
    """One Cockpit rendering that carries every screen the script walks:
    a run with no meter and no budget (so the Finances screen shows its
    honest empty states) and a Library whose assets someone ELSE controls
    (so Overview's binding block renders). Unescaped, because the script
    quotes what a human READS, not what the markup spells. The run holds
    two units awaiting a ruling, because the script quotes that chip's label
    at a count above one, where it reads in the plural."""
    run = run_fixture(meter=None)
    run["draft"] = dict(run["draft"],
                        units=UNITS + [u("d/w.py::q2", role="unclear")])
    return html.unescape(build_shell([run], None, [], LIB))


# Every string the script puts in the presenter's mouth as something the
# viewer can SEE. Each must be in the doc AND on the page — the two-sided
# pin: renaming one without the other goes red.
ON_SCREEN = (
    # Overview
    "structural family",
    "in duplicate clusters",
    "units need your ruling",
    "gate — what it can answer",
    "Changes that bind you",
    "IDE session events",
    "What these words mean",
    # Audits → Scans
    "(= copies × areas, MODELED)",
    "the 4-step safety plan",
    # Audits → Ratify
    "Compose the accept-all rulings file",
    "What you are looking at — start here (2 minutes)",
    # Finances
    "no budget set",
    "not metered",
    "marginal outlay on plan",
)

# Wording the script must never carry: the retired button label and the
# action-reading it caused, plus the standing fear-language rule —
# never "delete your code"; always "consolidate, with proof".
RETIRED = (
    "Accept all open",
    "clears the queue in one click",
    "delete your code",
    "deletes your code",
    # the run card labels its one formula and reads its counts from the run's
    # files, and the Finances screen prints a zero-dollar line on the demo
    "Every number carries",
    "no dollar figure",
)


def test_every_on_screen_string_the_script_quotes_is_really_on_the_page():
    p = page()
    for s in ON_SCREEN:
        assert s in DOC, f"WALKTHROUGH.md never quotes {s!r}"
        assert s in p, f"the script quotes {s!r} but the Cockpit never says it"


def test_the_run_card_sentence_reads_one_family_as_the_card_draws_it():
    # the run card reads each chip's label by its own number, so the script
    # quotes the families chip at the count it names: one family, singular
    assert re.search(r'<div class="chip" data-ui-kind="data"><b>1</b><span><span class="term"'
                     r'[^>]*>structural family</span>', page()), (
        "the run card no longer draws one structural family as `1 structural family`")
    assert "6 units, 1 `structural family`," in DOC


def test_the_script_carries_no_retired_label_and_no_fear_language():
    for bad in RETIRED:
        assert bad.lower() not in DOC.lower(), f"WALKTHROUGH.md still says {bad!r}"


def test_the_opening_says_ambit_demo_runs_offline_not_the_whole_tour():
    # `ambit demo` itself uses no key and opens no connection, while beats 6
    # and 7 send the function and the gate's answers to an assistant's model
    # provider -- so each sentence of the opening paragraph that says how it
    # runs has the command as its subject.
    opening = " ".join(DOC.split("\n\n")[1].split())
    claims = [sentence for sentence in re.split(r"(?<=\.)\s+", opening)
              if "offline" in sentence or "network" in sentence]
    assert claims, "the opening paragraph no longer says how the demo runs"
    for sentence in claims:
        assert sentence.startswith("`ambit demo` "), sentence


def test_the_ratify_button_is_described_as_composing_not_as_acting():
    # the whole point of the compose verb: the button DOWNLOADS a file; nothing is
    # ruled until a human ingests it with `ambit ratify`. The script must
    # say that in the same breath it names the button.
    i = DOC.index("Compose the accept-all rulings file")
    beat = DOC[i:i + 700]
    assert "rulings-ledgerette-accept-all.json" in beat
    assert "ambit ratify" in beat


def test_the_ratify_command_reads_the_file_from_the_folder_it_was_downloaded_to():
    # the browser saves the accept-all file in its downloads folder, and
    # ambit ratify opens --rulings as typed, so the command names that folder
    assert "--rulings <downloads>/rulings-ledgerette-accept-all.json" in DOC
    assert "--rulings rulings-ledgerette-accept-all.json" not in DOC


def test_every_ambit_command_the_script_names_is_a_real_subcommand():
    choices = set()
    for a in build_parser()._subparsers._group_actions:
        choices |= set(a.choices)
    named = set(re.findall(r"`ambit ([a-z-]+)", DOC))
    assert named, "the script names no ambit command at all"
    assert named <= choices, f"not real subcommands: {sorted(named - choices)}"


def test_the_script_tells_a_stranger_how_to_get_the_ambit_command():
    # `ambit demo` is command-not-found until the
    # package is installed, so the script's first line cannot be the bare command.
    # Both the install that creates the console script and the no-install
    # fallback must be there, and the fallback must match the real entry
    # point declared in pyproject.toml.
    pyproject = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert 'ambit = "ambitgraph.cli:main"' in pyproject
    assert "pip install -e ." in DOC
    assert "python -m ambitgraph.cli demo" in DOC


def test_the_script_names_the_work_directory_flag():
    # a stranger must not have to discover --out from --help; the script says a
    # work directory is a concept.
    assert "--out" in DOC
    demo = [a.choices["demo"] for a in build_parser()._subparsers._group_actions
            if "demo" in a.choices][0]
    assert any("--out" in (a.option_strings or []) for a in demo._actions)


def test_the_script_accounts_for_both_duplicate_clusters_the_demo_shows():
    # the sample plants ONE byte-identical pair (dup001) but the scanner also
    # finds a genuine near-duplicate on its own (dup002). The Cockpit shows
    # both on Scans and on Ratify; a script that prepares the caller for one
    # leaves the second looking like a bug.
    assert "dup001" in DOC and "dup002" in DOC


def test_similarity_is_attributed_to_the_screen_that_actually_shows_it():
    # Scans shows severity; the similarity figure lives on Ratify's drift
    # report. The script must not promise similarity while the caller is
    # looking at Scans.
    scans = DOC[DOC.index("Audits → Scans"):DOC.index("Audits → Ratify")]
    assert "similarity" not in scans, \
        "the Scans beat promises a similarity number that screen never shows"


def test_the_honesty_ladder_rungs_are_named_where_the_script_claims_outward():
    # every outward claim states its rung and every number states its
    # method. These are the load-bearing labels: the
    # three method labels the screens themselves use, and the BUILT rung the
    # script claims out loud for what the engine can read and for the gate.
    for token in ("MEASURED", "MODELED", "ASSUMED", "BUILT"):
        assert token in DOC, token


def test_the_remaining_outward_claim_carries_its_limit_and_no_production_landing_is_claimed():
    # a BUILT claim performed cold is where a script over-reaches. The
    # Python executor's real-corpus refusal rate is stated in the same
    # breath as the claim, not discovered by the prospect later, and the
    # script claims no landing in anyone's production codebase.
    assert "71 duplicate clusters were REFUSED" in DOC
    for claim in ("dup019", "production codebase"):
        assert claim not in DOC, claim
    # ...and no client internals ride along with any outward claim
    for leak in ("webapp", ".jsp"):
        assert leak not in DOC.lower(), leak


# ---------------------------------------------------------------------------
# Required arguments: a guard that
# only checks the SUBCOMMAND word, never its flags/positionals, lets a script
# name a real subcommand with missing required arguments and still
# pass -- as `ambit merge --demo --execute` (no --scan/--cluster/--repo) and
# `ambit scan` (no repo positional) would.
# ---------------------------------------------------------------------------

def _leaf_specs(parser=None, prefix=()):
    """Every LEAF ambit subcommand (recursing into nested subparsers like
    `gate serve`), mapped to (required option flags, required positional
    count). Read straight from the real parser — never hand-typed — so this
    can never drift from what argparse will actually demand."""
    parser = parser or build_parser()
    specs = {}
    sub_actions = [a for a in parser._actions
                   if isinstance(a, argparse._SubParsersAction)]
    if sub_actions:
        for name, child in sub_actions[0].choices.items():
            specs.update(_leaf_specs(child, prefix + (name,)))
        return specs
    req_flags = [a.option_strings[0] for a in parser._actions
                 if a.option_strings and a.required]
    req_pos = sum(1 for a in parser._actions
                  if not a.option_strings and a.dest not in ("help", "cmd")
                  and a.nargs not in ("?", "*", argparse.REMAINDER))
    specs[" ".join(prefix)] = (req_flags, req_pos)
    return specs


def test_every_ambit_command_the_script_shows_carries_its_required_arguments():
    specs = _leaf_specs()
    checked = 0
    for m in re.finditer(r"`(ambit [^`]*)`", DOC):
        tokens = m.group(1).split()
        assert tokens[0] == "ambit"
        rest = tokens[1:]
        if not rest:
            continue                                # bare "`ambit`" itself
        # match the LONGEST known leaf prefix (handles "gate serve")
        leaf, remainder = None, None
        for n in (2, 1):
            cand = " ".join(rest[:n])
            if cand in specs:
                leaf, remainder = cand, rest[n:]
                break
        if leaf is None:
            continue                                # not a modeled leaf
        checked += 1
        req_flags, req_pos = specs[leaf]
        for f in req_flags:
            assert f in remainder, (
                f"WALKTHROUGH.md shows `{m.group(1)}` but `ambit {leaf}` "
                f"requires {f}, which this command line never carries")
        bare = [t for t in remainder if not t.startswith("-")]
        assert len(bare) >= req_pos, (
            f"WALKTHROUGH.md shows `{m.group(1)}` but `ambit {leaf}` "
            f"requires {req_pos} positional argument(s), which this command "
            f"line never carries")
    assert checked >= 5, "the required-args guard matched too few commands"


# ---------------------------------------------------------------------------
# Run-specific NUMBERS: a guard that
# renders a hand-built fixture (`page()` above) cannot pin a figure
# that only the real pipeline computes — 66.7%, the two clusters' own
# similarity/drift, the evidence file:lines. This runs the ACTUAL `ambit
# demo` once and reads its own Cockpit, so a report/renderer change that
# moves these numbers breaks THIS test, not just a first-time user's run.
# ---------------------------------------------------------------------------

@pytest.fixture(scope="module")
def demo_work(tmp_path_factory):
    """The work folder of one real `ambit demo` run, shared by the tests below.

    @return: the folder the demo wrote into (Path)
    """
    work = tmp_path_factory.mktemp("walkthrough_real_demo")
    rc = main(["demo", "--out", str(work)])
    assert rc == 0
    return work


@pytest.fixture(scope="module")
def real_cockpit(demo_work):
    raw = (demo_work / "scans" / "cockpit.html").read_text(encoding="utf-8")
    return html_mod.unescape(raw)


@pytest.fixture(scope="module")
def installed_cockpit(demo_work, tmp_path_factory):
    """The demo's Cockpit as an installed copy draws it.

    The Cockpit lists the instruction files it finds in the folder above the
    package. A checkout has them there; a copy installed from the wheel has
    none. This builds the page from the real demo's runs with --repo-root set
    to a folder that holds no such file, which is what an installed copy finds.

    @return: the page's text, entities unescaped (str)
    """
    bare = tmp_path_factory.mktemp("no_instruction_files")
    out = tmp_path_factory.mktemp("installed_page") / "cockpit.html"
    rc = main(["cockpit", "--runs", str(demo_work / "scans"), "--out", str(out),
               "--demo", "--repo-root", str(bare)])
    assert rc == 0
    return html_mod.unescape(out.read_text(encoding="utf-8"))


def _plain(s: str) -> str:
    # backticks are markdown styling and HTML tags are markup — neither is
    # part of the sentence a listener hears or a viewer reads. Stripped so a
    # number and its label can be pinned as one contiguous phrase even where
    # the styling happens to sit between them.
    s = re.sub(r"<[^>]+>", " ", s.replace("`", ""))
    return re.sub(r"\s+", " ", s)


NUMERIC_ON_SCREEN = (
    "6 units",
    "66.7%",
    "2 duplicate clusters",
    "6 units need your ruling",
    "2 copies across 1 area",
    "src/reports/monthly.py:8",
    "src/reports/weekly.py:8",
    "similarity 1.0",
    "drift 0.0",
    "0.7143",
    "0.1429",
)


def test_every_run_specific_number_the_script_quotes_is_on_the_real_cockpit(
        real_cockpit):
    doc_plain = _plain(DOC)
    page_plain = _plain(real_cockpit)
    for s in NUMERIC_ON_SCREEN:
        assert s in doc_plain, f"WALKTHROUGH.md never quotes {s!r}"
        assert s in page_plain, (
            f"the script quotes {s!r} but the REAL `ambit demo` Cockpit "
            f"never says it")


# What the script says the viewer sees only where the package runs from a
# checkout: the on-screen string, and the words its paragraph carries to say
# so. Every other on-screen string is on an installed copy's demo page too.
ONLY_FROM_A_CHECKOUT = {
    "Changes that bind you": ("from a checkout", "installed copy"),
}


def test_what_the_script_says_the_demo_shows_an_installed_copy_shows_too(
        installed_cockpit):
    page_plain = _plain(installed_cockpit)
    paragraphs = [" ".join(p.split()) for p in DOC.split("\n\n")]
    for s in ON_SCREEN:
        if _plain(s) in page_plain:
            assert s not in ONLY_FROM_A_CHECKOUT, (
                f"{s!r} is on an installed copy's demo page, so the script "
                f"need not call it checkout-only")
            continue
        assert s in ONLY_FROM_A_CHECKOUT, (
            f"the script quotes {s!r} as on the demo's page, and an installed "
            f"copy's demo page never says it")
        quoting = [p for p in paragraphs if s in p]
        assert quoting, f"no paragraph of WALKTHROUGH.md quotes {s!r}"
        for words in ONLY_FROM_A_CHECKOUT[s]:
            assert any(words in p for p in quoting), (
                f"an installed copy's demo page never shows {s!r}, and the "
                f"paragraph that quotes it does not say {words!r}")


COUNT_WORDS = {2: "two", 3: "three", 4: "four", 5: "five"}


def _audits_destinations(page_text):
    """The labels of the tiles in the Audits sub-nav, in page order.

    @param page_text: the Cockpit page, entities unescaped (str)
    @return: the tile labels (list of str)
    """
    nav = re.search(r'<nav[^>]*aria-label="Audits destinations"[^>]*>(.*?)</nav>',
                    page_text, re.S)
    assert nav, "the page has no Audits sub-nav"
    return re.findall(r'class="cp-jump__lbl">([^<]+)<', nav.group(1))


def test_the_script_counts_and_names_the_audits_destinations_the_page_has(
        real_cockpit):
    labels = _audits_destinations(real_cockpit)
    counting = [" ".join(p.split()) for p in DOC.split("\n\n")
                if "destinations in its sub-nav" in " ".join(p.split())]
    assert len(counting) == 1, "the script no longer counts the Audits destinations"
    sentence = counting[0]
    assert COUNT_WORDS[len(labels)] + " destinations" in sentence, (
        f"the Audits sub-nav has {len(labels)} tiles ({labels}) and the "
        f"script counts otherwise")
    for label in labels:
        assert label in sentence, f"the script never names the {label!r} tile"


def _fold_entries(page_text):
    """The terms the Ratify screen's opening fold defines: its entry titles.

    @param page_text: the Cockpit page, entities unescaped (str)
    @return: the titles, in page order, white space folded (list of str)
    """
    fold = re.search(r'<details class="explainer"[^>]*>\s*<summary>What you are '
                     r'looking at.*?</details>', page_text, re.S)
    assert fold, "the page has no opening fold on the Ratify screen"
    return [" ".join(re.sub(r"<[^>]+>", " ", title).split())
            for title in re.findall(r"<dt>(.*?)</dt>", fold.group(0), re.S)]


def test_the_vocabulary_the_script_says_the_fold_defines_is_what_it_defines(
        real_cockpit):
    entries = [entry.lower() for entry in _fold_entries(real_cockpit)]
    assert entries, "the fold defines no term at all"
    listed = re.search(r"defines the vocabulary this screen uses \(([^)]*)\)",
                       " ".join(DOC.split()))
    assert listed, "the script no longer lists the vocabulary the fold defines"
    for term in (part.strip() for part in listed.group(1).split(",")):
        assert term.lower() in entries, (
            f"the script says the fold defines {term!r}; the fold's entries "
            f"are {entries}")


def test_the_library_beat_says_what_an_installed_copys_shelf_holds(
        installed_cockpit):
    beat = " ".join(DOC[DOC.index("**5. Library"):DOC.index("**6.")].split())
    if "no instruction assets found" in _plain(installed_cockpit):
        for words in ("from a checkout", "installed copy"):
            assert words in beat, (
                f"an installed copy's Library shelf is empty, and the Library "
                f"beat does not say {words!r}")


def test_the_gate_beat_names_the_optional_package_its_server_needs():
    import tomllib
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    gate_extra = project["project"]["optional-dependencies"]["gate"]
    assert any(requirement.startswith("mcp") for requirement in gate_extra)
    beat = " ".join(DOC[DOC.index("**7."):].split())
    assert "ambit gate serve" in beat
    assert "`mcp`" in beat, (
        "the gate beat shows `ambit gate serve` and never names the optional "
        "mcp package the base install leaves out")


def test_the_new_shapes_are_named_and_their_merge_rung_says_fixture():
    # The tool's REACH (async, whole classes, rename
    # drift) is built and measured, but the four-step sequence reaching
    # green on those shapes is proven on FIXTURES — no real-corpus example
    # qualifies. The script must name the shapes AND the rung, in the same
    # beat, or it implies a real-corpus consolidation that never happened.
    beat = DOC[DOC.index("**6."):DOC.index("**7.")]
    for shape in ("async def", "class", "rename"):
        assert shape in beat, f"beat 6 never names the {shape!r} shape"
    assert "FIXTURE" in beat or "fixture" in beat, (
        "beat 6 claims the new shapes merge without saying the proof is a "
        "fixture — that reads as a real-corpus consolidation")


def test_the_refused_byte_identical_duplicate_is_the_safety_beat():
    # the demo's strongest moment: the one byte-identical cluster in the
    # whole corpus, REFUSED, because its four sites bind different hidden
    # constants. If this drops out of the script, the census breakdown
    # becomes a list of failures instead of the proof it is.
    beat = DOC[DOC.index("**6."):DOC.index("**7.")]
    assert "dup004" in beat
    assert "byte-identical" in beat
    assert "four" in beat.lower()
    assert "refused" in beat.lower()


def test_the_real_world_python_claim_is_not_made_and_no_built_lane_is_unbuilt():
    # `ambit merge --parameterized` is built and ships, so the script never
    # calls parameterized consolidation unbuilt; and it never claims the
    # merge consolidates real-world Python, since the corpus census it
    # narrates holds no cluster that merged
    low = " ".join(DOC.lower().split())
    assert "not yet built" not in low
    assert "awaits parameterized consolidation" not in low
    for overclaim in ("consolidates real-world python today",
                      "works on real-world python",
                      "proven on real-world python"):
        assert overclaim not in low, f"beat 6 claims {overclaim!r}"
