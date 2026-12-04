"""Execute the page's REAL emitted JS in node — closing a false-green class:
string-presence assertions on JS source stay green while the function is
behaviorally broken. These helpers extract a
top-level `function name(...) {...}` from the emitted source and run it under
node with a caller-supplied stub environment, so tests exercise the code the
browser will actually run.
"""
import json
import pathlib
import re
import shutil
import subprocess
import tempfile

NODE = shutil.which("node")


def served_modules(next_dir) -> tuple:
    """The page module names the producer serves, in the order it serves them.

    Read from the `_MODULES` declaration rather than globbed from the
    directory. A glob reports which files exist, and what a page assembled by
    concatenation depends on is which files are SERVED and in what ORDER, so a
    glob would both include a module that ships to nobody and lose the one
    property that decides whether a shared function is in scope.
    """
    source = (pathlib.Path(next_dir) / "__init__.py").read_text(encoding="utf-8")
    match = re.search(r"_MODULES\s*=\s*\((.*?)\)", source, re.S)
    if not match:
        raise AssertionError("_MODULES is no longer a parenthesised literal "
                             "in %s/__init__.py" % next_dir)
    return tuple(re.findall(r'"([^"]+\.js)"', match.group(1)))


def served_source(next_dir, subject: str, deps=()) -> str:
    """Source for one served module plus whichever dependencies are served.

    Concatenated in the producer's own order, because that is the only import
    mechanism these modules have and any other order exercises an arrangement
    that never ships.

    SUBJECT must be served or this raises: a pin whose subject is not in the
    page cannot say anything about the page, and skipping it silently would
    turn a missing subject into a passing test.

    A DEP the producer does not serve is SKIPPED rather than read. That is what
    lets one of these pins run against a tree where the dependency has not been
    added yet: it renders what that tree actually serves and fails on the
    MARKUP, instead of failing to open a file and reporting a missing
    dependency under the subject's name. A red whose message names the harness
    sends its reader to the harness while the defect sits in the page.

    Which modules must be served, and in what order, is a population claim and
    is not asserted here -- it belongs to the pin that reads the declaration
    directly, so that a dependency dropped from the page reds that pin on its
    own assertion rather than quietly changing what this one renders.
    """
    order = served_modules(next_dir)
    if subject not in order:
        raise AssertionError("%s is not served by _MODULES %r, so a pin over "
                             "it describes no page" % (subject, order))
    wanted = set(deps) | {subject}
    return "\n".join((pathlib.Path(next_dir) / name).read_text(encoding="utf-8")
                     for name in order if name in wanted)


def extract_fn(js: str, name: str) -> str:
    """The emitted JS declares top-level functions at column 0 and closes
    them with a column-0 `}` — slice one out by name."""
    m = re.search(rf"^function {re.escape(name)}\(", js, re.M)
    if not m:
        raise AssertionError(f"function {name} not found in emitted JS")
    end = js.index("\n}", m.start())
    return js[m.start():end + 2]


def node_eval(script: str, payload) -> dict:
    """Run `script` under node with PAYLOAD defined; the script must print
    one JSON document on stdout."""
    full = f"var PAYLOAD = {json.dumps(payload)};\n{script}"
    # a real page's state does not fit on a Windows command line
    # (WinError 206 at ~32 KB, which a 90-unit queue exceeds) — run it
    # from a file, so the harness scales with the artifacts instead
    # of capping them
    with tempfile.TemporaryDirectory() as d:
        f = pathlib.Path(d) / 'run.js'
        f.write_text(full, encoding="utf-8", newline=chr(10))
        # node writes UTF-8 (library.js emits glyphs such as U+25CF, the
        # unlinked-file marker); pinning the codec here keeps this machine's
        # default locale (cp1252) from crashing on bytes it cannot represent
        r = subprocess.run([NODE, str(f)], capture_output=True,
                           encoding="utf-8", timeout=60)
    assert r.returncode == 0, f"node failed:\n{r.stderr[:2000]}"
    return json.loads(r.stdout)
