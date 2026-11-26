# -*- coding: utf-8 -*-
"""ambit_map/assistant.py -- the instruction set: what a person is told so that
their own assistant can write the explanations, and the product never has to.

WHAT THIS MODULE HIDES: how the three steps are worded and where they appear.
The same three steps are shown on the terminal, in the run folder's readme and
on the served page, and they come from ONE list here -- three surfaces with
three wordings is how a person follows two of them and gets stuck.

IT NAMES PLACES ON THE MACHINE ON PURPOSE. A person has to find the task file
to hand it to their assistant, so these surfaces print real paths. That is
safe only because none of them is ever carried into an exported payload: the
export's own guarantee is pinned on the engine side, and this lane's own half
is that everything it writes lands under the run directory.

NOTHING HERE OPENS A WINDOW UNASKED. The page is opened through a caller's own
opener, and a person who asked for no browser gets none.
"""

#: The three steps, in order, worded once and shown on every surface.
STEPS = (
    "1. Open the task file and hand it to your assistant.",
    "2. Have your assistant write its answers into the results file.",
    "3. Rebuild the map; the explanations appear on each file's page.",
)

#: What the page says about where the run stands. The three states are three
#: different facts for the person waiting, so each gets its own sentence.
_STATE_LINES = {
    "waiting": "Waiting for the results file to be written.",
    "received": "The results file has arrived and is being read.",
    "done": "The explanations are in the map.",
}


class Page:
    """One rendering of the instruction page: its full text, the line a person
    copies, and the sentence naming where the run stands."""

    def __init__(self, text, copy_line, state_line):
        """Hold one rendering's three parts.

        @param text: the page's full text (str)
        @param copy_line: the line a person copies (str)
        @param state_line: the sentence naming where the run stands (str)
        """
        self.text = text
        self.copy_line = copy_line
        self.state_line = state_line


def state_line(state):
    """The sentence naming where the run stands.

    @param state: one of "waiting", "received" or "done" (str)
    @return: the sentence for that state (str)
    @raises KeyError: when the state is not one of the three
    """
    return _STATE_LINES[state]   # the fixed sentence for this state; an unknown state raises KeyError


def build_page(state, run_dir, task_path, results_path, folder):
    """Render the instruction page a person reads while the run waits.

    Logic: the state sentence, the three steps, the copy line, and the three
    paths a person needs -- the folder being mapped, the task to hand over,
    and the results file to write. Every path is printed because a person
    cannot act on a description of a location.

    @param state: where the run stands (str)
    @param run_dir: the run directory (str)
    @param task_path: the task file to hand to an assistant (str)
    @param results_path: the file the answers are written into (str)
    @param folder: the folder being mapped (str)
    @return: the rendered page (Page)
    """
    line_to_copy = task_path
    body = [
        "Explanations for %s" % folder,
        state_line(state),
        "",
    ]
    body.extend(STEPS)
    body.extend([
        "",
        "The task file: %s" % task_path,
        "Write the answers to: %s" % results_path,
        "This run: %s" % run_dir,
    ])
    return Page("\n".join(body), line_to_copy, state_line(state))


def build_readme(run_dir, task_path, results_path, folder):
    """The same three steps, written into the run folder for a person who
    finds the folder before the page.

    @param run_dir: the run directory (str)
    @param task_path: the task file to hand to an assistant (str)
    @param results_path: the file the answers are written into (str)
    @param folder: the folder being mapped (str)
    @return: the readme's text (str)
    """
    body = ["Explanations for %s" % folder, ""]
    body.extend(STEPS)
    body.extend([
        "",
        "The task file: %s" % task_path,
        "Write the answers to: %s" % results_path,
        "This run: %s" % run_dir,
    ])
    return "\n".join(body)


def terminal_text(run_dir, task_path, results_path, folder):
    """The same three steps, printed where the person already is.

    @param run_dir: the run directory (str)
    @param task_path: the task file to hand to an assistant (str)
    @param results_path: the file the answers are written into (str)
    @param folder: the folder being mapped (str)
    @return: the terminal's text (str)
    """
    body = ["Explanations for %s" % folder, ""]
    body.extend(STEPS)
    body.extend([
        "",
        "Task:    %s" % task_path,
        "Answers: %s" % results_path,
        "Run:     %s" % run_dir,
    ])
    return "\n".join(body)


def show(state, no_open, opener, run_dir, task_path, results_path, folder):
    """Render the page and, unless a person asked for no browser, open it.

    Logic: the page is always built, so the terminal and the readme can carry
    the same words; the opener is called only when a browser was wanted.

    @param state: where the run stands (str)
    @param no_open: True when the person asked for no browser (bool)
    @param opener: called with the page's text when a browser is wanted (callable)
    @param run_dir: the run directory (str)
    @param task_path: the task file to hand to an assistant (str)
    @param results_path: the file the answers are written into (str)
    @param folder: the folder being mapped (str)
    @return: the rendered page (Page)
    """
    page = build_page(state, run_dir, task_path, results_path, folder)
    if not no_open:
        opener(page.text)
    return page
