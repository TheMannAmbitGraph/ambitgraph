"""timing_detector.py -- static census of timing-sensitive code in test files.

The library behind tests/test_timing_census.py: it parses every test file
with the stdlib ast module (no clocks, no execution) and classifies each
timing-shaped construct so the guard can hold two invariants:

  * every IN-SCOPE timing assertion sits in a function marked
    ``@pytest.mark.timing`` (or, when the function is not a collectible
    test, in the allow-list with an inline reason);
  * every function marked ``timing`` carries at least one detected row.

CATEGORIES
  in scope (the function must be marked ``timing``):
    duration_vs_literal          a clock-tainted value compared to a number
    duration_vs_duration         two clock-tainted values compared
                                 (deadline while-loops)
    duration_vs_named_threshold  a clock-tainted value compared to a named
                                 constant
    sleep_in_timed_function      time.sleep inside a function that also
                                 measures a clock
    sleep_tolerance              time.sleep whose argument references a
                                 named timing constant
    wait_assert                  a wait(timeout=N) consumed by an assert, or
                                 a join(timeout=N) whose target's aliveness
                                 or exitcode is asserted in the same function
  out of scope (printed, never marked):
    hang_guard                   any other timeout= keyword -- a safety
                                 budget against hangs, not a timing claim
    clock_fixture_input          a clock read used only as data (grant
                                 windows, timestamps), never asserted as a
                                 duration
  needs classification:
    bare_sleep                   time.sleep of a plain literal in an
                                 untimed function -- must be marked timing
                                 or carry an allow-list entry

TAINT RULE: a name is tainted when bound (directly or through arithmetic,
tuple unpack, or augmented assignment) from time.time, time.perf_counter,
time.monotonic, time.process_time, time.thread_time (each incl. _ns),
time.time_ns, datetime.now/utcnow, timeit.timeit, timeit.default_timer, or
from another tainted name.  Taint is per function scope, collected to a
fixed point so a read above the binding line still counts.
"""
import ast
import os

# clock functions whose return value taints the name it is bound to
CLOCK_CALLS = {
    ("time", "time"), ("time", "time_ns"),
    ("time", "perf_counter"), ("time", "perf_counter_ns"),
    ("time", "monotonic"), ("time", "monotonic_ns"),
    ("time", "process_time"), ("time", "process_time_ns"),
    ("time", "thread_time"), ("time", "thread_time_ns"),
    ("timeit", "timeit"), ("timeit", "default_timer"),
    ("datetime", "now"), ("datetime", "utcnow"),
}

# attribute names that carry a duration measured somewhere this file cannot
# see -- a scan result's own elapsed seconds, handed back as data. Taint
# normally starts at a clock CALL, but a test can assert on a duration without
# ever reading a clock itself, and that assertion is a timing claim all the
# same.
#
# THIS SOURCE IS DELIBERATELY WIDER THAN IT IS PRECISE, and the width is the
# point: a name cannot prove the value was measured, so an ordinary field
# called `.seconds` is taken for a duration too. That costs a demanded timing
# mark on a test that never measured anything -- a loud, visible cost a reader
# resolves once. Narrowing it buys precision with silence instead: a genuine
# timing guard reads as EMPTY to the census, which is the failure this set
# exists to end. Prefer the noisy error to the quiet one; do not trim this set
# for tidiness.
DURATION_ATTRS = frozenset(("seconds", "elapsed", "duration"))

# categories whose rows force a timing mark on a collectible test function
IN_SCOPE = frozenset((
    "duration_vs_literal", "duration_vs_duration",
    "duration_vs_named_threshold", "sleep_in_timed_function",
    "sleep_tolerance", "wait_assert",
))

# directories never walked for test files
SKIP_DIRS = {".git", "__pycache__", "build", "dist", ".venv", "node_modules",
             "ambitgraph.egg-info"}


def is_test_file(name):
    """Say whether a basename is a pytest test module or conftest."""
    return (name.startswith("test_") and name.endswith(".py")) or \
           name.endswith("_test.py") or name == "conftest.py"


def dotted(node):
    """Return the dotted-name string of a Name/Attribute chain, or None."""
    parts = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if isinstance(node, ast.Name):
        parts.append(node.id)
        return ".".join(reversed(parts))
    return None


class Row(object):
    """One classified finding: where it is, what it is, and its source line."""

    def __init__(self, file, unit, markable, line, category, evidence):
        self.file = file            # repo-relative path, forward slashes
        self.unit = unit            # enclosing top-level function (or Class.method)
        self.markable = markable    # True when the unit is a collectible test
        self.line = line
        self.category = category
        self.evidence = evidence

    def key(self):
        """The (file, unit) pair the allow-list and the mark map key on."""
        return (self.file, self.unit)

    def __repr__(self):
        return "{0}:{1} [{2}] {3} :: {4}".format(
            self.file, self.line, self.category, self.unit, self.evidence)


class _UnitScanner(object):
    """Scans ONE top-level unit (a test function, a helper function, a class
    method, or the module's own scope) of one parsed file.

    Steps: collect the assert context of the whole unit (which call nodes an
    assert consumes, which dotted names asserts mention); then walk each
    scope (the unit body plus every nested def) computing clock taint to a
    fixed point and classifying comparisons, sleeps, and timeout keywords;
    finally settle join(timeout=) calls against the asserted names and, when
    the unit asserted nothing timing-shaped, demote its clock reads to
    clock_fixture_input rows."""

    def __init__(self, relpath, src_lines, unit, markable, clock_names,
                 sleep_names):
        self.relpath = relpath
        self.lines = src_lines
        self.unit = unit
        self.markable = markable
        self.clock_names = clock_names   # bare aliases of clock functions
        self.sleep_names = sleep_names   # bare aliases of time.sleep
        self.rows = []
        self.clock_lines = []            # lines where a clock is read
        self.assert_call_ids = set()     # id() of Call nodes inside asserts
        self.assert_dotted = set()       # dotted names mentioned in asserts
        self.joins = []                  # (line, receiver-dotted, evidence)

    # -------- helpers ---------------------------------------------------
    def line_of(self, lineno):
        """Return the stripped source line for an evidence column."""
        try:
            return self.lines[lineno - 1].strip()
        except IndexError:
            return "<line unavailable>"

    def add(self, lineno, category):
        """Append one Row for this unit at the given line."""
        self.rows.append(Row(self.relpath, self.unit, self.markable,
                             lineno, category, self.line_of(lineno)))

    def is_clock_call(self, call):
        """Say whether a Call node reads one of the known clocks."""
        d = dotted(call.func)
        if d is None:
            return False
        parts = d.split(".")
        if len(parts) >= 2 and tuple(parts[-2:]) in CLOCK_CALLS:
            return True
        # bare aliases bound by 'from time import perf_counter [as pc]'
        return len(parts) == 1 and parts[0] in self.clock_names

    def is_sleep_call(self, call):
        """Say whether a Call node is time.sleep (or a bare alias of it)."""
        d = dotted(call.func)
        if d is None:
            return False
        parts = d.split(".")
        if len(parts) >= 2 and tuple(parts[-2:]) == ("time", "sleep"):
            return True
        return len(parts) == 1 and parts[0] in self.sleep_names

    def expr_tainted(self, node, tainted):
        """Say whether an expression carries clock taint."""
        if isinstance(node, ast.Call):
            if self.is_clock_call(node):
                return True
            d = dotted(node.func)
            if d and d.split(".")[-1] in ("total_seconds", "timestamp"):
                return True
            # min()/max()/abs()/... of a tainted argument stays a duration
            if d in ("min", "max", "abs", "sum", "round", "float", "int"):
                return any(self.expr_tainted(a, tainted) for a in node.args)
            return False
        if isinstance(node, ast.Name):
            return node.id in tainted
        if isinstance(node, ast.Attribute):
            # tainted either because this dotted name was bound from a clock
            # in this scope, or because the attribute NAMES a duration the
            # measuring happened elsewhere for (see DURATION_ATTRS)
            return dotted(node) in tainted or node.attr in DURATION_ATTRS
        if isinstance(node, ast.BinOp):
            return self.expr_tainted(node.left, tainted) or \
                   self.expr_tainted(node.right, tainted)
        if isinstance(node, ast.UnaryOp):
            return self.expr_tainted(node.operand, tainted)
        if isinstance(node, ast.IfExp):
            return self.expr_tainted(node.body, tainted) or \
                   self.expr_tainted(node.orelse, tainted)
        return False

    def target_names(self, t):
        """Yield the plain and dotted names an assignment target binds."""
        if isinstance(t, ast.Name):
            yield t.id
        elif isinstance(t, ast.Attribute):
            d = dotted(t)
            if d:
                yield d
        elif isinstance(t, (ast.Tuple, ast.List)):
            for e in t.elts:
                for n in self.target_names(e):
                    yield n

    def iter_scope_stmts(self, body):
        """Yield every statement of one scope, descending through control
        flow but never into a nested function or class definition."""
        stack = list(body)
        while stack:
            stmt = stack.pop()
            yield stmt
            if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef,
                                 ast.ClassDef)):
                continue
            for field in ("body", "orelse", "finalbody"):
                stack.extend(getattr(stmt, field, []) or [])
            for h in getattr(stmt, "handlers", []) or []:
                stack.extend(h.body)

    def iter_scope_nodes(self, body):
        """Yield every AST node of one scope exactly once, never descending
        into a nested def (nested defs get their own scope walk)."""
        stack = list(body)
        while stack:
            node = stack.pop()
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef,
                                 ast.ClassDef)):
                continue
            yield node
            stack.extend(ast.iter_child_nodes(node))

    # -------- passes ----------------------------------------------------
    def collect_taint(self, body):
        """Collect the clock-tainted names of one scope to a fixed point."""
        tainted = set()
        changed = True
        while changed:
            changed = False
            for stmt in self.iter_scope_stmts(body):
                targets, value = None, None
                if isinstance(stmt, ast.Assign):
                    targets, value = stmt.targets, stmt.value
                elif isinstance(stmt, ast.AnnAssign) and stmt.value is not None:
                    targets, value = [stmt.target], stmt.value
                elif isinstance(stmt, ast.AugAssign):
                    targets, value = [stmt.target], stmt.value
                if value is None:
                    continue
                if self.expr_tainted(value, tainted):
                    for t in targets:
                        for name in self.target_names(t):
                            if name not in tainted:
                                tainted.add(name)
                                changed = True
        return tainted

    def collect_asserts(self, body):
        """Record, over the WHOLE unit (nested defs included), which Call
        nodes sit inside an assert and which dotted names asserts mention."""
        for node in ast.walk(_Holder(body)):
            if not isinstance(node, ast.Assert):
                continue
            for sub in ast.walk(node.test):
                if isinstance(sub, ast.Call):
                    self.assert_call_ids.add(id(sub))
                d = dotted(sub) if isinstance(sub, (ast.Attribute,
                                                    ast.Name)) else None
                if d:
                    self.assert_dotted.add(d)

    def classify_compare(self, cmp_node, tainted):
        """Name the duration category of one comparison, or None."""
        sides = [cmp_node.left] + list(cmp_node.comparators)
        taints = [self.expr_tainted(s, tainted) for s in sides]
        if not any(taints):
            return None
        if sum(1 for t in taints if t) >= 2:
            return "duration_vs_duration"
        for s, t in zip(sides, taints):
            if t:
                continue
            if isinstance(s, ast.Constant) and isinstance(s.value, (int, float)):
                return "duration_vs_literal"
            if isinstance(s, ast.UnaryOp) and isinstance(s.operand, ast.Constant):
                return "duration_vs_literal"
            if isinstance(s, ast.BinOp):
                # literal arithmetic like 2 * 0.5 still bounds by a literal
                consts = all(isinstance(x, (ast.Constant, ast.BinOp, ast.UnaryOp))
                             for x in (s.left, s.right))
                if consts:
                    return "duration_vs_literal"
            if isinstance(s, (ast.Name, ast.Attribute)):
                return "duration_vs_named_threshold"
        return "duration_vs_named_threshold"

    def scan_scope(self, body):
        """Classify one scope's nodes, then recurse into its nested defs."""
        tainted = self.collect_taint(body)
        # a scope counts as timed when it binds taint or reads a clock inline
        has_clock = bool(tainted) or any(
            isinstance(n, ast.Call) and self.is_clock_call(n)
            for n in self.iter_scope_nodes(body))
        for node in self.iter_scope_nodes(body):
            if isinstance(node, ast.Compare):
                cat = self.classify_compare(node, tainted)
                if cat:
                    self.add(node.lineno, cat)
            elif isinstance(node, ast.Call):
                if self.is_clock_call(node):
                    self.clock_lines.append(node.lineno)
                if self.is_sleep_call(node):
                    self.classify_sleep(node, has_clock)
                else:
                    self.classify_timeout_kwarg(node)
        for stmt in self.iter_scope_stmts(body):
            if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
                self.scan_scope(stmt.body)

    def classify_sleep(self, node, has_clock):
        """Sort one time.sleep call into its category by scope and argument."""
        if has_clock:
            self.add(node.lineno, "sleep_in_timed_function")
            return
        # an argument that references a name is a tolerance for a constant
        named_arg = any(
            isinstance(sub, (ast.Name, ast.Attribute))
            for a in node.args for sub in ast.walk(a))
        self.add(node.lineno, "sleep_tolerance" if named_arg else "bare_sleep")

    def classify_timeout_kwarg(self, node):
        """Sort one timeout= keyword into wait_assert, a join candidate, or
        a hang_guard."""
        if not any(kw.arg == "timeout" for kw in node.keywords):
            return
        tail = (dotted(node.func) or "").split(".")[-1]
        if tail == "wait" and id(node) in self.assert_call_ids:
            self.add(node.lineno, "wait_assert")
        elif tail == "join" and isinstance(node.func, ast.Attribute):
            receiver = dotted(node.func.value)
            self.joins.append((node.lineno, receiver))
        else:
            self.add(node.lineno, "hang_guard")

    def finish(self):
        """Settle joins against asserted names, then demote clock reads that
        never fed a timing assertion to clock_fixture_input rows."""
        for lineno, receiver in self.joins:
            asserted = receiver is not None and (
                receiver + ".exitcode" in self.assert_dotted or
                receiver + ".is_alive" in self.assert_dotted)
            self.add(lineno, "wait_assert" if asserted else "hang_guard")
        if not any(r.category in IN_SCOPE for r in self.rows):
            for lineno in self.clock_lines:
                self.add(lineno, "clock_fixture_input")
        return self.rows


class _Holder(ast.stmt):
    """A throwaway statement node whose only job is handing a body list to
    ast.walk in one call."""
    _fields = ("body",)

    def __init__(self, body):
        self.body = body


def _aliases(tree):
    """Return (clock_aliases, sleep_aliases): bare names bound by
    'from time import X [as Y]' that reach a clock or time.sleep."""
    clocks, sleeps = set(), set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module in (
                "time", "timeit", "datetime"):
            for a in node.names:
                if (node.module, a.name) in CLOCK_CALLS:
                    clocks.add(a.asname or a.name)
                if node.module == "time" and a.name == "sleep":
                    sleeps.add(a.asname or a.name)
    return clocks, sleeps


def _timing_marked(decorators):
    """Say whether a decorator list carries pytest.mark.timing."""
    for dec in decorators:
        target = dec.func if isinstance(dec, ast.Call) else dec
        d = dotted(target) or ""
        if d.endswith("mark.timing"):
            return True
    return False


def scan_source(src, relpath):
    """Scan one file's source text.

    Steps: parse; harvest import aliases; split the module into top-level
    units (functions, class methods, and the module's residual scope); scan
    each unit; return (rows, marked_units, ok)."""
    try:
        tree = ast.parse(src, filename=relpath)
    except SyntaxError:
        return [], set(), False
    lines = src.splitlines()
    clock_names, sleep_names = _aliases(tree)
    rows, marked = [], set()

    def scan_unit(name, body, decorators, markable):
        """Scan one unit end to end and fold its rows into the file's."""
        if _timing_marked(decorators):
            marked.add((relpath, name))
        sc = _UnitScanner(relpath, lines, name, markable, clock_names,
                          sleep_names)
        sc.collect_asserts(body)
        sc.scan_scope(body)
        rows.extend(sc.finish())

    residual = []
    for stmt in tree.body:
        if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
            scan_unit(stmt.name, stmt.body, stmt.decorator_list,
                      stmt.name.startswith("test"))
        elif isinstance(stmt, ast.ClassDef):
            for sub in stmt.body:
                if isinstance(sub, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    scan_unit(stmt.name + "." + sub.name, sub.body,
                              sub.decorator_list,
                              stmt.name.startswith("Test") and
                              sub.name.startswith("test"))
        else:
            residual.append(stmt)
    if residual:
        scan_unit("<module>", residual, [], False)
    return rows, marked, True


def _local_helper_imports(path, repo_root):
    """Return sibling .py helper modules a test file imports, as paths."""
    out = set()
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            tree = ast.parse(fh.read())
    except (SyntaxError, OSError):
        return out
    here = os.path.dirname(path)
    mods = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            mods.update(a.name.split(".")[0] for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            mods.add(node.module.split(".")[0])
    for m in mods:
        for base in (here, repo_root, os.path.join(repo_root, "tests")):
            cand = os.path.join(base, m + ".py")
            if os.path.isfile(cand):
                out.add(os.path.abspath(cand))
    return out


def scan_repo(repo_root):
    """Scan every test file (and locally imported test helper) under a repo.

    Steps: walk the tree collecting test files; add each file's sibling
    helper imports; scan each file; return a dict with the rows, the marked
    units, and the passed/scanned file counts."""
    repo_root = os.path.abspath(repo_root)
    test_files = []
    for dirpath, dirnames, filenames in os.walk(repo_root):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS)
        for fn in sorted(filenames):
            if is_test_file(fn):
                test_files.append(os.path.join(dirpath, fn))
    helpers = set()
    for tf in test_files:
        helpers |= _local_helper_imports(tf, repo_root)
    helpers -= set(os.path.abspath(t) for t in test_files)

    rows, marked, passed, scanned = [], set(), 0, 0
    for path in test_files + sorted(helpers):
        rel = os.path.relpath(path, repo_root).replace("\\", "/")
        scanned += 1
        try:
            with open(path, "r", encoding="utf-8", errors="replace") as fh:
                src = fh.read()
        except OSError:
            continue
        file_rows, file_marked, ok = scan_source(src, rel)
        if ok:
            passed += 1
        rows.extend(file_rows)
        marked |= file_marked
    rows.sort(key=lambda r: (r.file, r.line))
    return {"rows": rows, "marked": marked,
            "passed": passed, "scanned": scanned}


# ---------------------------------------------------------------- allow-list

ALLOW_NAME = "timing_census_allow.txt"


def parse_allow_list(path):
    """Parse the allow-list file into {(file, unit): reason}.

    Each entry line reads '<file>::<unit> -- <reason>'; blank lines and
    '#' comments are skipped; a malformed line (no '::', or no inline
    reason after ' -- ') is returned in the errors list."""
    entries, errors = {}, []
    if not os.path.isfile(path):
        return entries, errors
    with open(path, "r", encoding="utf-8") as fh:
        for n, raw in enumerate(fh, 1):
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            if " -- " not in line:
                errors.append("line {0}: no inline ' -- reason': {1}".format(
                    n, line))
                continue
            target, reason = line.split(" -- ", 1)
            if "::" not in target or not reason.strip():
                errors.append("line {0}: want '<file>::<unit> -- <reason>':"
                              " {1}".format(n, line))
                continue
            file_part, unit = target.split("::", 1)
            entries[(file_part.strip(), unit.strip())] = reason.strip()
    return entries, errors


def find_allow_lists(repo_root):
    """Return every allow list in the repository, so a list can sit beside the tests it covers.
    Logic: walks the tree the scan walks, skipping the same folders, and keeps each file named ALLOW_NAME.

    @param repo_root: the repository's root folder (str)
    @return: each list's repository-relative path with forward slashes, sorted (list of str)
    """
    found = []
    for dirpath, dirnames, filenames in os.walk(repo_root):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS)
        if ALLOW_NAME in filenames:
            path = os.path.join(dirpath, ALLOW_NAME)
            found.append(os.path.relpath(path, repo_root).replace("\\", "/"))
    return sorted(found)


def read_allow_lists(repo_root):
    """Read every allow list in the repository into one table of entries and one list of errors.
    Logic: parses each list the walk finds, each keyed from the repository root; each malformed line's error opens
    with its list's path; a key that two lists both carry is one error naming both, the first list's reason kept.

    @param repo_root: the repository's root folder (str)
    @return: the entries {(file, unit): reason} of every list, and the errors (tuple of dict and list of str)
    """
    entries, errors, home = {}, [], {}          # home: the list each kept key came from
    for list_path in find_allow_lists(repo_root):
        list_entries, list_errors = parse_allow_list(os.path.join(repo_root, list_path))
        errors.extend("{0} {1}".format(list_path, error) for error in list_errors)
        for key, reason in sorted(list_entries.items()):
            if key in home:
                errors.append("'{0}::{1}' is in both {2} and {3}".format(
                    key[0], key[1], home[key], list_path))
                continue
            home[key] = list_path
            entries[key] = reason
    return entries, errors


# ---------------------------------------------------------- positive control

# a planted dirty module carrying at least one instance of EVERY category;
# the guard refuses to give any clean verdict until all of these are seen
CONTROL_SOURCE = '''
import subprocess
import threading
import time
import pytest

BUDGET = 3.0

def test_planted_duration_vs_literal():
    start = time.perf_counter()
    elapsed = time.perf_counter() - start
    assert elapsed < 2.0
    time.sleep(0.01)

def test_planted_duration_vs_duration():
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        break

def test_planted_named_threshold():
    start = time.time()
    elapsed = time.time() - start
    assert elapsed < BUDGET

def test_planted_sleep_tolerance():
    time.sleep(BUDGET + 0.1)

def test_planted_wait_assert():
    done = threading.Event()
    assert done.wait(timeout=2)

def test_planted_join_exitcode():
    procs = []
    for p in procs:
        p.join(timeout=60)
        assert p.exitcode == 0

def test_planted_hang_guard():
    subprocess.run(["true"], timeout=5)

def test_planted_bare_sleep():
    time.sleep(0.05)

def test_planted_clock_fixture():
    wall = time.time()
    window = {"until": wall + 60}
    assert window

@pytest.mark.timing
def test_planted_marked():
    start = time.perf_counter()
    assert time.perf_counter() - start < 1.0

@pytest.mark.timing
def test_planted_rate_from_a_duration_attribute():
    result = run_scan()
    measured_rate = result.seconds / result.preflight_files
    assert measured_rate <= BUDGET

def test_planted_duration_attribute_that_measures_nothing():
    booking = parse_booking()
    assert booking.seconds <= BUDGET

def test_planted_duration_attribute_outside_the_name_set():
    """The limit's shape, not a defect. `.took` holds a duration and is not in
    the recognised name set, so this row is deliberately NOT detected. The
    exact-count table is what pins that: if a later widening adds this name,
    a row appears here, the count no longer matches, and the control refuses --
    so widening the set has to be a decision someone writes down, and can never
    be a drift nobody noticed."""
    span = run_step()
    assert span.took <= BUDGET
'''

# the exact count of each planted category the control scan must yield
CONTROL_EXPECTED = {
    "duration_vs_literal": 2,
    "duration_vs_duration": 1,
    # three planted rows: a clock-read compared to a named budget, a rate
    # divided out of a duration-named attribute, and the attribute compared
    # bare -- the last of these measures nothing and is planted on purpose,
    # because a name-sourced duration cannot tell it from the real ones
    "duration_vs_named_threshold": 3,
    "sleep_in_timed_function": 1,
    "sleep_tolerance": 1,
    "wait_assert": 2,
    "hang_guard": 1,
    "bare_sleep": 1,
    "clock_fixture_input": 1,
}


def run_control():
    """Scan the planted control module and compare against expectations.

    Returns (ok, missing): ok only when every planted category matches its
    expected count EXACTLY AND the planted timing mark was seen. Equality
    cuts both ways: a count below its expectation is a blind rule, a count
    above it is a rule firing twice for one row -- both make the instrument
    unfit to judge, so both refuse."""
    rows, marked, ok = scan_source(CONTROL_SOURCE, "control_fixture.py")
    if not ok:
        return False, ["control fixture failed to parse"]
    got = {}
    for r in rows:
        got[r.category] = got.get(r.category, 0) + 1
    missing = []
    for cat in sorted(set(CONTROL_EXPECTED) | set(got)):
        want = CONTROL_EXPECTED.get(cat, 0)
        if got.get(cat, 0) != want:
            missing.append("{0}: wanted exactly {1}, got {2}".format(
                cat, want, got.get(cat, 0)))
    if ("control_fixture.py", "test_planted_marked") not in marked:
        missing.append("timing mark on test_planted_marked not seen")
    return (not missing), missing


# ------------------------------------------------------------------ verdict

def evaluate(repo_root):
    """Run the whole guard: positive control, repo scan, allow-list check.

    Steps: run the planted control and refuse (control_ok False, nothing
    scanned) when it is blind; scan the repo's test files; parse the
    allow-list; compute each violation set; return everything in one dict."""
    report = {
        "control_ok": False, "control_missing": [],
        "rows": [], "marked": set(), "passed": 0, "scanned": 0,
        "allow": {}, "allow_errors": [],
        "unmarked": [],       # in-scope rows in test functions with no mark
        "unclassified": [],   # in-scope rows in helpers with no allow entry
        "vacuous": [],        # timing-marked units with no detected row
        "bare": [],           # bare sleeps with no mark and no allow entry
        "stale_allow": [],    # allow entries matching no detected row
    }
    ctrl_ok, missing = run_control()
    report["control_ok"], report["control_missing"] = ctrl_ok, missing
    if not ctrl_ok:
        return report

    scan = scan_repo(repo_root)
    rows, marked = scan["rows"], scan["marked"]
    report.update(rows=rows, marked=marked,
                  passed=scan["passed"], scanned=scan["scanned"])
    allow, allow_errors = read_allow_lists(repo_root)     # every list the walk meets, one union
    report["allow"], report["allow_errors"] = allow, allow_errors

    # allow-list entries may cover: bare sleeps, clock fixture inputs, and
    # in-scope rows sitting in units pytest can never mark
    allowable_keys = set()
    for r in rows:
        if r.category in ("bare_sleep", "clock_fixture_input"):
            allowable_keys.add(r.key())
        elif r.category in IN_SCOPE and not r.markable:
            allowable_keys.add(r.key())

    for r in rows:
        if r.category in IN_SCOPE:
            if r.markable and r.key() not in marked:
                report["unmarked"].append(r)
            elif not r.markable and r.key() not in allow:
                report["unclassified"].append(r)
        elif r.category == "bare_sleep":
            if r.key() not in marked and r.key() not in allow:
                report["bare"].append(r)

    # a mark with no detected row is vacuous either way (a marker needs its
    # own census); a bare sleep under a mark counts as the declared row
    covered = set(r.key() for r in rows
                  if r.category in IN_SCOPE or r.category == "bare_sleep")
    report["vacuous"] = sorted(k for k in marked if k not in covered)
    report["stale_allow"] = sorted(k for k in allow
                                   if k not in allowable_keys)
    return report


def clean(report):
    """Say whether a report carries no violation of either direction."""
    return bool(report["control_ok"]) and not (
        report["unmarked"] or report["unclassified"] or report["vacuous"]
        or report["bare"] or report["stale_allow"]
        or report["allow_errors"] or report["passed"] != report["scanned"])


def render(report):
    """Format a report as the instrument's printed lines.

    The block opens with the control verdict, prints every list IN FULL
    (in-scope rows with their mark state, the out-of-scope hang guards and
    clock fixture inputs, the bare sleeps, the allow-list state), and ends
    with the TOTAL line -- PARTIAL before it when files failed to parse."""
    out = []
    if not report["control_ok"]:
        out.append("CONTROL FAILED: planted fixture not fully detected: "
                   + "; ".join(report["control_missing"]))
        out.append("refusing to judge the repo with a blind instrument.")
        out.append("TOTAL: 0 - passed 0 - scanned 0")
        return out
    out.append("POSITIVE CONTROL PASSED: all {0} planted categories "
               "detected.".format(len(CONTROL_EXPECTED)))
    rows = report["rows"]
    by_cat = {}
    for r in rows:
        by_cat.setdefault(r.category, []).append(r)

    def emit(title, items):
        out.append("")
        out.append("{0} ({1}):".format(title, len(items)))
        for r in items:
            out.append("  " + repr(r))

    in_scope_rows = [r for r in rows if r.category in IN_SCOPE]
    emit("IN SCOPE -- marked timing or allow-listed", in_scope_rows)
    emit("OUT OF SCOPE -- hang guards (timeout= safety budgets)",
         by_cat.get("hang_guard", []))
    emit("OUT OF SCOPE -- clock reads used as fixture data",
         by_cat.get("clock_fixture_input", []))
    emit("BARE SLEEPS -- each needs a timing mark or an allow entry",
         by_cat.get("bare_sleep", []))
    out.append("")
    out.append("MARKED UNITS ({0}):".format(len(report["marked"])))
    for f, u in sorted(report["marked"]):
        out.append("  {0}::{1}".format(f, u))
    out.append("ALLOW ENTRIES ({0}):".format(len(report["allow"])))
    for (f, u), reason in sorted(report["allow"].items()):
        out.append("  {0}::{1} -- {2}".format(f, u, reason))

    for name, label in (
            ("unmarked", "RED unmarked in-scope rows"),
            ("unclassified", "RED in-scope rows in unmarkable units "
                             "lacking an allow entry"),
            ("vacuous", "RED timing marks with no detected row"),
            ("bare", "RED unclassified bare sleeps"),
            ("stale_allow", "RED stale allow entries"),
            ("allow_errors", "RED malformed allow lines")):
        items = report[name]
        out.append("")
        out.append("{0} ({1}):".format(label, len(items)))
        for item in items:
            out.append("  " + (repr(item) if isinstance(item, Row)
                               else str(item)))
    out.append("")
    if report["passed"] != report["scanned"]:
        out.append("PARTIAL")
    out.append("TOTAL: {0} - passed {1} - scanned {2}".format(
        len(rows), report["passed"], report["scanned"]))
    return out


def main(argv=None):
    """CLI entry: evaluate the repo above this file and print the report."""
    import sys
    # the report must survive a cp1252 console, never crash on it
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    report = evaluate(repo_root)
    for line in render(report):
        print(line)
    if not report["control_ok"]:
        return 6
    if report["passed"] != report["scanned"]:
        return 1
    return 0 if clean(report) else 2


if __name__ == "__main__":
    import sys
    sys.exit(main())
