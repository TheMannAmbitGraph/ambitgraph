# The tests

This folder is AmbitGraph's own test suite. It runs from a clone of this repository.

## Run them

From the root of the clone:

    python -m pip install -e ".[dev]"
    python -m pytest tests -q -m "not timing"

The first command installs AmbitGraph from the clone, together with the packages the tests import: `pytest`, `mcp`, `jsonschema` and `setuptools`. The second runs every test except the timed ones, which have their own section below. On a laptop it takes about half an hour, printing a dot for each test as it goes.

Where your system names the interpreter `python3`, type that in place of `python`.

## What a run needs

- Python 3.11 or newer.
- `git` on your PATH. Some tests build small repositories of their own in a temporary folder.

Two groups of tests need more, and skip without it. Each skip says why.

- **Node.js.** The tests that run the pages' own scripts skip when `node` is not on your PATH.
- **A browser driven by Playwright.** The tests that open a page in a real browser skip when Playwright is not installed. To run them, install it and its browser: `python -m pip install -e ".[ui]"`, then `python -m playwright install chromium`.

## The timed tests

Tests marked `timing` assert how long something takes, so their result depends on what else the machine is doing. The run above leaves them out. Run them alone, on a machine that is doing nothing else:

    python -m pytest tests -q -m timing
