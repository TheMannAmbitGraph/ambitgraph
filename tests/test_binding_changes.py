"""Authority flows down, visibility
flows both ways.

A manager may always decide for a subordinate, and no such decision is
ever silent. The three mechanisms below implement that:

  (a) DOWN — a "Changes that bind you" Block on Overview, rendering every
      instruction a manager set for you (the CONTROL edge, already in the
      Library data) with its current fingerprint, so a change you have not
      acknowledged is visible the moment you open the page;
  (b) THE ACKNOWLEDGMENT EDGE — "seen" is itself a recorded event, so the
      manager knows you know, WHEN THE MECHANISM FOR IT EXISTS.
      The page writes nothing, so acknowledging always records it for this
      browser; ONLY when this build's own engine tree actually has
      the cockpit event script (a checkout, never a wheel) does it also hand
      you the exact one-line command that appends the event to the ledger
      the manager's feed reads. Absent that script, the browser-local
      sentence stands alone -- already true by itself, and the block-level
      promise of it is gated the same way;
  (c) the SESSION-START ANNOUNCEMENT — the hook that already surfaces
      pinned tasks also says, in the IDE chat, which binding instructions
      changed since you acknowledged them.

Fear pillars unchanged: notification never executes anything. It says,
plainly, what was decided, by whom, for whom.
"""
import json
import re
from pathlib import Path

import jsexec
from ambitgraph.shell import _SHELL_JS, build_shell

from test_shell import run_fixture

BS = chr(92)          # the escape this file asserts on, unmangled
WALKTHROUGH = (Path(__file__).resolve().parents[1] / "ambitgraph"
               / "WALKTHROUGH.md")


def asset(name, locked=False, control="the holder", sha1="aaa111",
          mtype="policy"):
    return {"name": name, "kind": mtype, "mtype": mtype, "path": f"x/{name}",
            "owner": "manager", "may_edit": control, "control": control,
            "binds": "personal", "locked": locked, "editable": not locked,
            "sha1": sha1, "text": "body"}


LIB = [asset("budget.json", locked=True, control="the manager", sha1="b0"),
       asset("team-practices.md", control="the team lead", sha1="t0"),
       asset("my-notes.md", control="the holder", sha1="m0")]


def block_of(html, key="overview.binding"):
    return html.split(f'data-panel="{key}"')[1].split("</section>")[0]


# --- (a) what binds you ----------------------------------------------------

def test_overview_carries_a_changes_that_bind_you_block():
    html = build_shell([run_fixture()], None, [], LIB)
    assert 'data-panel="overview.binding"' in html
    # the block's title
    assert "Changes that bind you" in html


def test_only_the_instructions_someone_else_controls_are_listed():
    body = block_of(build_shell([run_fixture()], None, [], LIB))
    assert "budget.json" in body
    assert "team-practices.md" in body
    # a file YOU control does not bind you — it is not a manager's decision
    assert "my-notes.md" not in body


def test_each_binding_row_names_who_decided_it():
    body = block_of(build_shell([run_fixture()], None, [], LIB))
    assert "the manager" in body
    assert "the team lead" in body


def test_each_binding_row_carries_the_version_it_is_at():
    body = block_of(build_shell([run_fixture()], None, [], LIB))
    assert 'data-binding="budget.json"' in body
    assert 'data-sha1="b0"' in body


def test_a_holder_with_no_manager_set_instruction_gets_no_block():
    html = build_shell([run_fixture()], None, [],
                       [asset("my-notes.md", control="the holder")])
    # the SECTION, not the selector the page's own JS names
    assert '<section class="cp-panel" data-panel="overview.binding"'         not in html


def test_the_block_never_claims_a_decision_it_cannot_see():
    """The page is static and acknowledgment lives in the viewer's own
    browser, so the SERVER cannot know what is new. It renders every
    binding instruction and lets the page hide what this viewer already
    acknowledged — it must never print 'changed' as a server-side fact."""
    body = block_of(build_shell([run_fixture()], None, [], LIB))
    assert "changed since you acknowledged" not in body
    assert "acknowledge" in body.lower()


# --- (b) the acknowledgment edge ------------------------------------------

def test_the_page_carries_the_acknowledgment_mechanism():
    js = _SHELL_JS
    assert "function cpBindingSeen(" in js
    assert "cpStore('binding-seen'" in js.replace('"', "'")


def test_acknowledging_hands_over_the_exact_command():
    """The command line only names the cockpit event script when THIS
    build's own repo_root actually has it (a checkout, never a wheel) --
    the command is offered only when the script it names exists.
    `cockpit_event_available=True` here is exactly that checkout case."""
    body = block_of(build_shell([run_fixture()], None, [], LIB,
                                cockpit_event_available=True))
    assert "cockpit_event.py" in body
    assert "--type acknowledged" in body
    assert "--asset" in body and "--sha1" in body


def test_acknowledging_without_the_script_stands_alone_honestly():
    """When this build's repo_root does NOT have the cockpit event script
    (a wheel install, or any --repo-root without it), the row must never
    name a command the visitor cannot run -- the browser-local acknowledge
    sentence stands alone, which is already true by itself."""
    body = block_of(build_shell([run_fixture()], None, [], LIB,
                                cockpit_event_available=False))
    assert "cockpit_event.py" not in body
    assert "acknowledging records it in this browser" in body


def test_the_manager_knows_promise_gates_with_the_mechanism():
    """The block-level sentence
    "Acknowledging is itself a recorded event, so they know you know" is
    the ONLY reason the ledger command exists -- it must render ONLY
    alongside that command, never standing alone as a promise with every
    mechanism for making it true removed from the page."""
    with_mechanism = block_of(build_shell([run_fixture()], None, [], LIB,
                                          cockpit_event_available=True))
    without_mechanism = block_of(build_shell([run_fixture()], None, [], LIB,
                                             cockpit_event_available=False))
    assert "so they know you know" in with_mechanism
    assert "so they know you know" not in without_mechanism
    # the surrounding sentence about who decided it is unconditional --
    # it is true whether or not the ledger mechanism exists
    assert "each row names who decided it" in without_mechanism


def test_the_command_is_worded_from_the_repository_root_not_cwd_relative():
    """The rendered command must never read as though it will work
    from whatever directory the reader happens to be in -- the
    cwd-relativity is fixed IN WORDS, never by rendering an absolute path
    (an absolute path carries personal data and must never ship into
    shareable HTML)."""
    body = block_of(build_shell([run_fixture()], None, [], LIB,
                                cockpit_event_available=True))
    assert "from the repository root" in body
    assert "C:" not in body and "/home/" not in body and "/Users/" not in body


def _repo_root_help(subcommand):
    """The --repo-root help text as argparse itself holds it for one
    subcommand -- read from the LIVE parser, never from the source text,
    so a split string literal cannot hide a reverted sentence."""
    import argparse
    from ambitgraph.cli import build_parser
    for action in build_parser()._actions:
        if isinstance(action, argparse._SubParsersAction):
            sub = action.choices[subcommand]
            for opt in sub._actions:
                if "--repo-root" in opt.option_strings:
                    return opt.help
    raise AssertionError(f"{subcommand} has no --repo-root option")


def test_the_repo_root_help_tells_the_wheel_reader_the_truth():
    """The --repo-root help must be true under the natural wheel
    reading -- in an installed copy the default resolves to nothing
    useful, so the sentence must say to pass the project root. Both
    subcommands carry it; changing either to a false wording ('the
    current directory' / 'where you ran this') must red here."""
    for subcommand in ("mds", "cockpit"):
        text = _repo_root_help(subcommand)
        assert "the engine's own source tree when run from a checkout" in text, subcommand
        assert "in an installed copy, pass your project root explicitly" in text, subcommand


def test_the_walkthroughs_promise_names_only_the_browser_record():
    """The shipped walkthrough says an acknowledgement is recorded in the
    reader's browser, which is all the page itself does. The ledger line
    the page offers needs a script the public repository and the package
    do not carry, so the walkthrough never promises it, and never reverts
    to the form that promised every reader a recorded event. It also never
    calls the reader's copy 'this one': demo.py copies the file beside a
    wheel-only install, where that would be false."""
    text = WALKTHROUGH.read_text(encoding="utf-8").replace("\n", " ")
    assert "acknowledging it is recorded in this browser the moment you click" in text
    assert "engine checkout" not in text
    assert "acknowledgment is itself a recorded event" not in text
    assert "like this one" not in text






# --- (c) the session-start announcement ------------------------------------













def test_the_binding_island_can_never_close_the_script_element():
    """The binding island's `<` escape must reach the page: written with
    ONE backslash in source, Python reads it as plain '<' — a no-op
    replace and an island a hostile asset name could close. Pinned here
    so the class cannot come back on any data island."""
    lib = [asset("<script>alert(1)</script>", control="the manager")]
    html = build_shell([run_fixture()], None, [], lib)
    island = html.split('id="cp-binding-data">')[1].split("</script>")[0]
    assert "<" not in island
    assert (BS + "u003c") in island
    json.loads(island.replace(BS + "u003c", "<"))


