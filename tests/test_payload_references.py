"""tests/test_payload_references.py -- the payload-reference guard.

THE RULE, written here on purpose (an undocumented exception gets deleted
by the next editor who cannot see why it exists): every path-like token
found in a string constant across ALL THREE shipped packages (the
pyproject.toml [tool.setuptools] `packages` list: ambitgraph, ambit_map,
ambit_map.dialects) must satisfy ONE of two arms.

  ARM 1 -- the token resolves to a file that genuinely ships inside the
  installed payload. The payload is DECLARATION, not directory presence:
  the declared packages' OWN .py files, plus
  whatever [tool.setuptools.package-data]'s globs actually MATCH -- never
  every file merely sitting inside a package directory (a planted
  undeclared .md inside a package must NOT
  pass ARM 1; a real wheel build shows a directory-presence guard wrong). The
  package LIST is reused from tests/_shipped.py's
  pyproject-parsing walk (_distribution_units()) -- imported, never
  re-derived or hardcoded here -- and package-data is parsed straight
  from pyproject.toml with tomllib, so this guard cannot silently fall
  behind either declaration.

  ARM 2 -- the token names a file the RUN ITSELF EMITS beside its own
  output (the codebase's own copy-beside shape), or whose render is
  GATED on the target's own existence. The LEGAL PRECEDENT for this
  shape, cited by name:
    * ambitgraph/demo.py's run_demo -- WALKTHROUGH.md is copied beside the
      built demo cockpit from Path(__file__).with_name("WALKTHROUGH.md"),
      and only when that source .exists().
  An existence-gated reference is legal BY CONSTRUCTION: the token cannot
  reach output unless its target is actually present. Detecting that code
  SHAPE generically (walking for `Path(__file__).with_name(...).exists()`)
  is exactly the kind of cleverness this guard avoids -- so ARM 2 is not
  auto-detected. It is a CURATED ALLOWLIST below, keyed by
  (module, token), each entry carrying its own written reason, so the
  guard's exceptions are DATA with reasons, not a comment nobody re-reads. The
  reason is actually READ by _arm2_ok, and a
  reason under 40 characters does not clear the arm -- an empty string
  never passes the way a curated entry does. A token
  that clears neither arm is a VIOLATION.

MECHANICS: every shipped .py file is parsed with `ast`. Every STRING
CONSTANT node's value is scanned with a path-like regex -- a token
containing "/" and ending in one of
.py/.md/.json/.html/.txt/.toml/.cfg/.sh/.ps1, OR prefixed tools/, docs/,
or tests/ -- EXCEPT a constant sitting in docstring position or as a bare
expression-statement (`ast` reports exactly where those are; a `#`
comment never reaches `ast` at all, so it needs no exemption of its own).
The scan is COMPOSITION-AWARE -- a token split
across an f-string interpolation, `+` concatenation, `%` formatting,
`.format()`, `.join()`, or a `Path(...) / ...` join is reconstructed
before the regex runs, so a one-keystroke refactor of a literal into any
of those shapes cannot silently blind the guard (see `_compose` below for
the exact policy per shape, and why Path-join/`.format()`/`.join()` are
NOT placeholder-friendly the way f-strings and `+` are). Backslash
separators are normalized to `/` before matching either way. The
same regex also walks shipped .md FILE TEXT
(`find_path_like_tokens_in_text` / `text_violations`) -- WALKTHROUGH.md
ships in the wheel and repeats user-visible prose the .py-only scan
could never see.

The case this guard is shaped around: the cockpit-event script path token
in ambitgraph/shell.py, inside the Cockpit's "Changes that bind you" block,
tells a visitor to run a dev-only IDE-hook script
that never ships in the wheel. As an UNCONDITIONAL f-string it is a
violation; the shape of that red is recorded at the bottom of this file.

shell.py's `_binding_panel` renders that
instruction ONLY when the engine tree's own cockpit-event script
exists (threaded down from cli.py's build_cockpit_html, the same
`p.exists()` shape `_library_assets` already uses for the canon files)
-- an ABSENT script means the browser-local "acknowledging records it in
this browser" sentence stands alone, which is already true by itself.
The gate reads the ENGINE'S OWN TREE
(`ambitgraph.cli._cockpit_event_probe_base()`), never --repo-root -- a
canon-docs pointer a checkout developer legitimately points at somebody
else's project, which must not make their OWN dev tooling disappear from
the page. This
AST-based scanner has no notion of runtime control flow -- it walks every
string Constant/composed node regardless of which branch of an `if`
renders it, so the legitimate, existence-gated cockpit-event script path
literal still surfaces as a match. That is exactly ARM 2's DOCUMENTED
SUB-FORM ("a token whose render is
gated on its target's own existence is legal by construction") -- so it is
a curated ALLOWLIST entry below (with a written reason), the same as every
other ARM-2 site, rather than a special-cased detector for the `.exists()`
shape (which is the kind of
cleverness this guard avoids).

Everything else the walk turns up is either payload (ARM 1) or one of the
ALLOWLIST's curated ARM-2 sites below -- each checked by hand,
with its own reason, rather than narrowing the regex to make the number
look smaller.
"""
import ast
import re
import tomllib
from pathlib import Path

# Reused, never hardcoded: the SAME pyproject-parsed package LIST every
# shipped-file guard reads, so this guard's notion of "the declared
# packages" and theirs can never silently drift apart.
import _shipped

REPO = Path(__file__).resolve().parent.parent


# ---------------------------------------------------------------------------
# extraction -- pure over source text, so the self-tests below can feed a
# planted violation (or a planted docstring) without touching disk.
# ---------------------------------------------------------------------------

_SEG = r"[A-Za-z0-9_.-]+"
_EXT = r"(?:py|md|json|html|txt|toml|cfg|sh|ps1)"
# alt 1: a real path segment (or more) ending in a recognized extension,
# with a boundary check so "map/disclosures.jsonl" cannot be misread as
# "map/disclosures.json" plus a stray "l".
# alt 2: anything prefixed tools/, docs/, or tests/, extension or not.
#
# MUTATION LADDER (each alternative is independently pinned below --
# a guard nobody has seen fail on EACH alternative separately is a guard
# whose other half nobody actually knows works; the single
# planted-violation fixture satisfies both alternatives at once, so
# deleting either one alone would leave it green):
#   delete alt-1 (only "|(?:tools|docs|tests)/..." survives) -> RED on
#     test_the_guard_catches_a_planted_extension_only_violation, and
#     blind to every real ALLOWLIST token that is extension-ending but
#     NOT folder-prefixed (results/*.json, map/*.json,
#     app/main.py, ...).
#   delete alt-2 (only the extension half survives) -> RED on
#     test_the_guard_catches_a_planted_prefix_only_violation (a
#     folder-prefixed token with no recognized extension, e.g.
#     a bare tools/ subdirectory reference, stops matching).
_TOKEN_RE = re.compile(
    rf"(?:{_SEG}/)+{_SEG}\.{_EXT}(?![A-Za-z0-9])"
    rf"|(?:tools|docs|tests)/(?:{_SEG}/)*{_SEG}"
)

_PLACEHOLDER = "PLACEHOLDER"


def _normalize(value: str) -> str:
    """Backslash separators normalized to '/' before matching. A
    Windows-style literal ("tools\\cockpit_event.py") names exactly the
    same customer-visible path as its forward-slash spelling and must not
    escape the guard by punctuation alone."""
    return value.replace("\\", "/")


def _compose(node):
    """Best-effort reconstruction of NODE's string value across the
    composition shapes the module docstring names, so a token split by
    composition (rather
    than sitting whole inside one ast.Constant) still reaches the regex.
    Returns None for a shape this function does not resolve at all (a
    bare variable reference, an unhandled call); otherwise returns
    (value, has_placeholder) -- has_placeholder says whether ANY part of
    VALUE stands in for something this function could not resolve.

    Two different policies, deliberately:

    * ast.JoinedStr (f-strings), ast.BinOp Add (+), and %-formatting
      substitute an opaque PLACEHOLDER for any part they cannot resolve
      (an interpolated variable, an unresolvable expression) rather than
      giving up on the whole string -- these shapes exist PRECISELY to
      splice a literal-with-a-gap ("tools/{SCRIPT}"), and the literal
      fragments around the gap are exactly what a customer-visible
      instruction string is made of. Downstream, a placeholder-tainted
      result is matched ONLY against the folder-prefix (tools, docs, tests)
      alternative (see _iter_matches) -- never the bare-extension one --
      because a placeholder can stand for anything, and this codebase
      builds plenty of legitimate per-item output/candidate paths this
      same way (f"graph/{node_id}.html", f"{pkg}/__init__.py", ...) that
      are not customer-visible instructions and must not flood the guard
      just because they happen to end in a recognized extension. A
      literal "tools/", "docs/", or "tests/" prefix is never a
      placeholder artifact, so it stays a meaningful signal even with a
      gap later in the string.

    * Path-join division (Path(x) / y / z) and the .format()/.join()
      CALL forms require EVERY part to resolve to a literal -- if ANY
      part is unresolved OR itself placeholder-tainted, the whole
      composition is None (untracked), never PLACEHOLDER-substituted.
      Those shapes build filesystem paths from a RUNTIME root all over
      this codebase (`resolved_repo_root / "tools" / "cockpit_event.py"`
      is exactly such a call, and it is legitimate code computing where
      to look, never a customer-visible string); tolerating an
      unresolvable part there would flood the guard with tokens for
      ordinary path arithmetic that never reaches a customer as text.
    """
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return _normalize(node.value), False

    if isinstance(node, ast.JoinedStr):
        parts = []
        placeholder = False
        for v in node.values:
            if isinstance(v, ast.Constant) and isinstance(v.value, str):
                parts.append(_normalize(v.value))
            else:
                parts.append(_PLACEHOLDER)
                placeholder = True
        return "".join(parts), placeholder

    if isinstance(node, ast.BinOp):
        if isinstance(node.op, ast.Add):
            left = _compose(node.left)
            right = _compose(node.right)
            if left is None and right is None:
                return None
            lval, lph = left if left is not None else (_PLACEHOLDER, True)
            rval, rph = right if right is not None else (_PLACEHOLDER, True)
            return lval + rval, (lph or rph)

        if isinstance(node.op, ast.Mod):
            left = _compose(node.left)
            if left is None:
                return None
            lval, lph = left
            if isinstance(node.right, ast.Tuple):
                values = [_compose(e) for e in node.right.elts]
            else:
                values = [_compose(node.right)]
            it = iter(values)
            placeholder = [lph]

            def _sub(_m, _it=it, _ph=placeholder):
                v = next(_it, None)
                if v is None:
                    _ph[0] = True
                    return _PLACEHOLDER
                vval, vph = v
                if vph:
                    _ph[0] = True
                return vval

            result = re.sub(r"%[a-zA-Z]", _sub, lval)
            return result, placeholder[0]

        if isinstance(node.op, ast.Div):
            # Path("tools") / "cockpit_event.py" -- a filesystem join,
            # not a customer-visible string. Only a FULLY constant,
            # placeholder-free chain counts (see the policy note above):
            # any unresolvable OR placeholder-tainted segment (almost
            # always a runtime root) drops the whole composition instead
            # of flooding the guard with PLACEHOLDER/... tokens for
            # ordinary path arithmetic.
            left = _compose(node.left)
            right = _compose(node.right)
            if left is None or right is None:
                return None
            lval, lph = left
            rval, rph = right
            if lph or rph:
                return None
            return lval + "/" + rval, False

        return None

    if isinstance(node, ast.Call):
        func = node.func
        if isinstance(func, ast.Name) and func.id in ("Path", "str") \
                and node.args:
            return _compose(node.args[0])
        if isinstance(func, ast.Attribute):
            if func.attr == "format":
                receiver = _compose(func.value)
                if receiver is None:
                    return None
                rval, rph = receiver
                if rph:
                    return None
                args = [_compose(a) for a in node.args]
                if any(a is None for a in args):
                    return None
                arg_vals = [a[0] for a in args]
                any_ph = any(a[1] for a in args)
                counter = [0]

                def _sub(m, _args=arg_vals, _counter=counter):
                    idx = m.group(1)
                    if idx == "":
                        i = _counter[0]
                        _counter[0] += 1
                    else:
                        i = int(idx)
                    return _args[i] if 0 <= i < len(_args) else _PLACEHOLDER

                result = re.sub(r"\{(\d*)\}", _sub, rval)
                return result, any_ph
            if func.attr == "join":
                sep = _compose(func.value)
                if sep is None or not node.args:
                    return None
                sval, sph = sep
                if sph:
                    return None
                arg0 = node.args[0]
                if isinstance(arg0, (ast.List, ast.Tuple)):
                    elts = [_compose(e) for e in arg0.elts]
                    if any(e is None for e in elts):
                        return None
                    evals = [e[0] for e in elts]
                    any_ph = any(e[1] for e in elts)
                    return sval.join(evals), any_ph
                return None
        return None

    return None


_TOKEN_RE_PREFIX_ONLY = re.compile(
    rf"(?:tools|docs|tests)/(?:{_SEG}/)*{_SEG}"
)


def _iter_matches(composed: str, has_placeholder: bool):
    """A placeholder-tainted composition is matched ONLY against the
    folder-prefix (tools, docs, tests) alternative -- never the bare-extension one
    (see `_compose`'s docstring for why: a placeholder can stand for
    anything, and this codebase legitimately builds per-item output and
    candidate paths this same way)."""
    pattern = _TOKEN_RE_PREFIX_ONLY if has_placeholder else _TOKEN_RE
    return pattern.finditer(composed)


_COMPOSITE_NODE_TYPES = (ast.JoinedStr, ast.BinOp, ast.Call)


def _docstring_and_bare_expr_ids(tree: ast.AST) -> set:
    """id() of every Constant(str) node sitting in docstring / bare
    expression-statement position -- any module, class, or function body
    whose statement is JUST a string. None of these ever reach emitted
    output; `ast` reports precisely where they are, so nothing here has
    to guess whether a literal "participates in an emitted-string
    context" (the too-clever check this guard avoids)."""
    ids = set()
    for node in ast.walk(tree):
        body = getattr(node, "body", None)
        if isinstance(body, list):
            for stmt in body:
                if (isinstance(stmt, ast.Expr)
                        and isinstance(stmt.value, ast.Constant)
                        and isinstance(stmt.value.value, str)):
                    ids.add(id(stmt.value))
    return ids


def find_path_like_tokens(source: str, filename: str = "<string>") -> list:
    """Every (lineno, token) path-like match in SOURCE's non-exempt string
    constants -- including tokens reconstructed across composition:
    f-strings, +, %, .format(), .join(), and Path(...)/... joins (see
    `_compose`). A pure function over text -- never a file read -- so the
    vacuity self-tests can plant a violation in a fixture string."""
    tree = ast.parse(source, filename=filename)
    exempt = _docstring_and_bare_expr_ids(tree)
    seen = set()
    hits = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            if id(node) in exempt:
                continue
            composed, has_placeholder = _normalize(node.value), False
        elif isinstance(node, _COMPOSITE_NODE_TYPES):
            result = _compose(node)
            if result is None:
                continue
            composed, has_placeholder = result
        else:
            continue
        lineno = getattr(node, "lineno", None)
        for m in _iter_matches(composed, has_placeholder):
            key = (lineno, m.group(0))
            if key in seen:
                continue
            seen.add(key)
            hits.append(key)
    return hits


def find_path_like_tokens_in_text(text: str) -> list:
    """Same regex, over a shipped .md file's PLAIN text -- no ast,
    so no docstring/bare-expr exemption applies (nothing in a shipped
    .md is ever "just a comment"). This is what lets WALKTHROUGH.md's own
    prose be checked: it ships in the wheel (package-data) and the
    .py-only ast scan above can never see inside it."""
    normalized = _normalize(text)
    hits = []
    for m in _TOKEN_RE.finditer(normalized):
        line = normalized[:m.start()].count("\n") + 1
        hits.append((line, m.group(0)))
    return hits


# ---------------------------------------------------------------------------
# ARM 1 -- the DECLARED payload: a package's own .py files, plus
# whatever [tool.setuptools.package-data] actually matches. NEVER every
# file merely sitting inside a package directory.
# ---------------------------------------------------------------------------

def _package_data_globs(repo_root: Path) -> dict:
    """[tool.setuptools.package-data] parsed straight from REPO_ROOT's
    pyproject.toml via tomllib -- {package_name: [glob_pattern, ...]} --
    never hardcoded here, so a new package-data entry is picked up
    automatically."""
    cfg = tomllib.loads(
        (repo_root / "pyproject.toml").read_text(encoding="utf-8"))
    return cfg.get("tool", {}).get("setuptools", {}).get("package-data", {})


def _payload_paths(repo_root: Path, units, package_data: dict) -> set:
    """ARM 1's payload: the declared packages' OWN .py
    files, plus whatever [tool.setuptools.package-data]'s globs actually
    MATCH -- never every file merely sitting inside a package directory
    (a planted undeclared .md inside a package must NOT pass; a real
    `pip wheel` build shows a directory-presence guard wrong -- such a
    guard clears a planted undeclared .md/.json that the built wheel
    provably does not contain).

    Pure over its own arguments (no REPO/pyproject reads of its own), so
    test_arm1_requires_declaration_not_mere_directory_presence can hand it
    a synthetic tmp_path package without touching the real tree;
    `_payload_relpaths()` below is the only caller that feeds it the real
    repo."""
    paths = set()
    for unit in units:
        unit_dir = repo_root / unit.replace(".", "/")
        if not unit_dir.is_dir():
            continue
        for p in sorted(unit_dir.rglob("*.py")):
            if "__pycache__" not in p.parts:
                paths.add(p)
    for pkg, patterns in package_data.items():
        pkg_dir = repo_root / pkg.replace(".", "/")
        if not pkg_dir.is_dir():
            continue
        for pattern in patterns:
            for p in sorted(pkg_dir.glob(pattern)):
                if p.is_file():
                    paths.add(p)
    return paths


def _payload_relpaths() -> set:
    """The real guard's payload: REPO's own declared package LIST (reused
    from tests/_shipped.py's _distribution_units(), never
    re-derived here) plus REPO's own [tool.setuptools.package-data]
    globs."""
    return {p.relative_to(REPO).as_posix()
            for p in _payload_paths(REPO,
                                    _shipped._distribution_units(),
                                    _package_data_globs(REPO))}


def _arm1_ok(token: str, payload: set) -> bool:
    """A token clears ARM 1 if some shipped file's own relative path IS
    that token, or ENDS with it on a "/" boundary (so a package-relative
    token like "ambitgraph/WALKTHROUGH.md" matches the repo-relative
    payload entry of the same name)."""
    for rel in payload:
        if rel == token or rel.endswith("/" + token):
            return True
    return False


# ---------------------------------------------------------------------------
# ARM 2 -- the curated allowlist. DATA with reasons, keyed by
# (module-relative-posix-path, token), file:line-independent (a token
# repeated on several lines of the same module needs only one entry).
# ---------------------------------------------------------------------------

_OUTPUT_TREE_REASON = (
    "names a file THIS SAME run creates or reads inside the user's own "
    "--out/--scan directory (results/*.json, map/*.json, or the sibling "
    "tasks.json default) -- never a reference into AmbitGraph's shipped "
    "payload or dev tree. It becomes real because this invocation writes "
    "it: the same \"the run supplies its own referent\" legality ARM 2's "
    "copy-beside precedent rests on, just without needing its own "
    ".exists() guard, because the file's creation is the command's own "
    "unconditional contract (scan writes results/symbols.json before "
    "anything downstream can name it; ratify writes map/ratified_map.json "
    "the same way).")

_TAXONOMY_LABEL_REASON = (
    "an edge-KIND identifier in ambit_map's own internal vocabulary "
    "(alongside \"include/static\", \"include/import.js\", "
    "\"include/require\") -- shaped like a path because JSP/JS include "
    "kinds are named after their source-language family, but never a "
    "filesystem reference either arm needs to verify; nothing points a "
    "customer at this string as something to open or run.")

_TARGET_REPO_EXAMPLE_REASON = (
    "an example / candidate relative path describing files inside a "
    "CUSTOMER'S OWN scanned target repository -- a dialect's entry-point "
    "detection heuristic, or a demo kit's illustrative table row -- never "
    "a reference to anything AmbitGraph itself ships or must contain.")

_WORKED_EXAMPLE_REASON = (
    "the file path of the worked example an instruction text shows an "
    "assistant -- an illustration of an answer's own `uid`, naming a file "
    "in nobody's repository; nothing points a customer at this string as "
    "something to open or run.")

_DEMO_FIXTURE_REASON = (
    "names a file ambitgraph/sample.py itself WRITES as the bundled demo "
    "repo's own fixture content (what `ambit demo` generates) -- a direct "
    "ARM 2 case, no stretch: the module naming it is the module creating "
    "it.")

_WALKTHROUGH_NARRATION_REASON = (
    "WALKTHROUGH.md's beat 2 narrates the bundled demo's OWN Scans "
    "screen, and these are the exact evidence-line paths "
    "ambitgraph/sample.py writes as the demo repo's fixture content -- "
    "the same files _DEMO_FIXTURE_REASON already clears for sample.py "
    "itself. The script describes what the demo shows on screen after "
    "`ambit demo` has already written those files; it is not a reference "
    "to anything the wheel must additionally contain.")

_CONTRACT_DOC_OUTPUT_TREE_REASON = (
    "ambit_map/ambit-mapllm-contract.md (the published "
    "ingestion-schema doc of the map layer, shipped via package-data the same way "
    "WALKTHROUGH.md is) narrates file names the SCAN ITSELF creates or "
    "reads inside the user's own --out/--scan directory (map/draft_map."
    "json, results/symbols.json, results/edges.json) -- the SAME output-"
    "tree files ambitgraph/cli.py, ambitgraph/pipeline.py, ambitgraph."
    "codelib.py, and ambit_map/load.py already carry an identical ARM-2 "
    "entry for under _OUTPUT_TREE_REASON, just narrated here in the doc "
    "a reader consults rather than in the code that writes them. Never a "
    "reference into AmbitGraph's own shipped payload: the file becomes "
    "real because the scan this doc describes writes it, the same "
    "\"the run supplies its own referent\" legality _OUTPUT_TREE_REASON "
    "already rests on -- this is its .md-narration twin, the same "
    "relationship _WALKTHROUGH_NARRATION_REASON already holds to "
    "_DEMO_FIXTURE_REASON.")

_CUSTOMER_ARG_EXAMPLE_REASON = (
    "an illustrative EXAMPLE value for a user-supplied CLI argument "
    "(their own JSP compile-gate script) inside --help text -- describes "
    "a file that would live in the USER's own project, never in "
    "AmbitGraph's payload or output tree; there is nothing here for "
    "either arm to verify exists.")

_SHORTHAND_REASON = (
    "plain-English shorthand for \"AGENTS.md or README.md\" inside --help "
    "text (joined with a bare \"/\" the way a sentence says \"A/B\"), not "
    "a filesystem path at all -- a regex artifact of two filenames "
    "sitting next to a slash. Flagged here deliberately so a future "
    "editor confirms it by re-reading this reason, rather than the guard "
    "silently growing a carve-out to dodge it.")

_JS_COMMENT_REASON = (
    "a maintainer-only note living inside a JS `/* ... */` comment nested "
    "in ambitgraph.shell._SHELL_JS -- shipped as inert bytes inside the "
    "rendered <script> tag, never surfaced as an instruction to a "
    "user (nothing renders it as visible text, nothing tells anyone "
    "to act on it). Python's `ast` has no notion of a JS comment, so it "
    "cannot be exempted the way a Python docstring is -- flagged here by "
    "hand instead of silently, per this guard's own exception "
    "discipline.")

_EXISTENCE_GATED_REASON = (
    "_binding_panel only emits this instruction when THIS BUILD's own "
    "ENGINE TREE (never --repo-root -- a canon-docs pointer a checkout "
    "developer legitimately points at somebody else's project) actually "
    "contains tools/cockpit_event.py -- threaded down from cli.py's "
    "build_cockpit_html via _cockpit_event_available(), the same "
    "`p.exists()` shape `_library_assets` already uses for AGENTS.md/"
    "README.md, just gated on the engine's own tree instead of the "
    "Library's canon root. Absent that script, the acknowledge sentence "
    "stands alone (already true by itself); the instruction never "
    "reaches a user who lacks the file. `ast` has no notion of the "
    "runtime `if cockpit_event_available` this literal sits behind, so "
    "it cannot be exempted like a docstring -- but a reference whose "
    "render is gated on its own target's existence is ARM 2's documented "
    "sub-form by construction (the codebase's own copy-beside .exists() "
    "precedent, just for a RENDER decision instead of a file copy), so "
    "it is curated here with its reason rather than the guard growing a "
    "generic control-flow detector for the `.exists()` shape.")

ALLOWLIST = {
    ("ambitgraph/cli.py", "../tasks.json"): _OUTPUT_TREE_REASON,
    ("ambitgraph/cli.py", "results/symbols.json"): _OUTPUT_TREE_REASON,
    ("ambitgraph/cli.py", "results/edges.json"): _OUTPUT_TREE_REASON,
    ("ambitgraph/cli.py", "results/duplication.json"): _OUTPUT_TREE_REASON,
    ("ambitgraph/cli.py", "map/ratified_map.json"): _OUTPUT_TREE_REASON,
    ("ambitgraph/cli.py", "map/draft_map.json"): _OUTPUT_TREE_REASON,
    ("ambitgraph/cli.py", "AGENTS.md/README.md"): _SHORTHAND_REASON,
    ("ambitgraph/cli.py", "scripts/jspc-javac.sh"):
        _CUSTOMER_ARG_EXAMPLE_REASON,

    ("ambit_map/load.py", "results/symbols.json"): _OUTPUT_TREE_REASON,
    ("ambit_map/load.py", "results/edges.json"): _OUTPUT_TREE_REASON,
    ("ambitgraph/pipeline.py", "results/text_capture.json"): _OUTPUT_TREE_REASON,

    # the explain stage's own two run-local answer files carry the same
    # output-tree legality as every results/*.json entry above -- the
    # engine's checking pass writes explain.carried.json on every scan,
    # and the direct door lets an assistant write explain.json itself,
    # both inside the run directory this invocation already owns.
    ("ambitgraph/explain_stage.py", "results/explain.carried.json"):
        _OUTPUT_TREE_REASON,
    ("ambitgraph/explain_stage.py", "results/explain.json"):
        _OUTPUT_TREE_REASON,
    # the explain task's worked example names its example file by this
    # path, in the answer's shape and in the results file's shape alike.
    ("ambitgraph/explain_stage.py", "src/app/cases.py"):
        _WORKED_EXAMPLE_REASON,

    # export.write_export's own
    # --out-tree artifact, alongside map.html/library.html -- the same
    # "this invocation writes it" legality as results/symbols.json above,
    # just conditional (no file at all when there's no real canvas to
    # draw for the default seed) rather than unconditional.
    ("ambit_map/export.py", "embed/graph.html"): _OUTPUT_TREE_REASON,
    # The SAME output-tree legality, the overview fragment.
    ("ambit_map/export.py", "embed/overview.html"): _OUTPUT_TREE_REASON,
    # The SAME output-tree legality, the library fragment.
    ("ambit_map/export.py", "embed/library.html"): _OUTPUT_TREE_REASON,

    ("ambitgraph/codelib.py", "results/symbols.json"): _OUTPUT_TREE_REASON,
    ("ambitgraph/pipeline.py", "results/symbols.json"): _OUTPUT_TREE_REASON,

    ("ambitgraph/gate.py", "map/ratified_map.json"): _OUTPUT_TREE_REASON,
    ("ambitgraph/gate.py", "map/draft_map.json"): _OUTPUT_TREE_REASON,

    ("ambitgraph/shell.py", "results/duplication.json"):
        _OUTPUT_TREE_REASON,
    ("ambitgraph/shell.py", "results/extract.json"): _OUTPUT_TREE_REASON,
    ("ambitgraph/shell.py", "map/draft_map.json"): _OUTPUT_TREE_REASON,
    ("ambitgraph/shell.py", "tests/jsexec.py"): _JS_COMMENT_REASON,
    ("ambitgraph/shell.py", "tools/cockpit_event.py"):
        _EXISTENCE_GATED_REASON,
    # The UrCode absence branch NAMES the two run
    # artifacts has_data() checks for, in the operator-facing sentence
    # saying which files are missing and how to produce them ("Rerun
    # ambit map <folder>") -- the same run-supplies-its-own-referent
    # legality as cli.py/load.py's identical tokens above, narrated in
    # screen copy the way _CONTRACT_DOC_OUTPUT_TREE_REASON's .md twin
    # already narrates them in a doc.
    ("ambitgraph/shell.py", "results/edges.json"): _OUTPUT_TREE_REASON,
    ("ambitgraph/shell.py", "results/symbols.json"): _OUTPUT_TREE_REASON,
    # the standalone page's absence message names the same two run
    # artifacts its has_data() gate checks for — the identical
    # run-supplies-its-own-referent legality as the entries above,
    # narrated on the preview page instead of the cockpit
    ("ambitgraph/omniscient_next/standalone.py", "results/edges.json"):
        _OUTPUT_TREE_REASON,
    ("ambitgraph/omniscient_next/standalone.py", "results/symbols.json"):
        _OUTPUT_TREE_REASON,

    # the reader-matrix dict carrying this key has a second home in
    # langmirror.py; paths.py keeps its own
    # literal of the same label at a lookup site, so all three modules
    # carry the curated taxonomy-label exception
    ("ambit_map/langmirror.py", "include/import.py"): _TAXONOMY_LABEL_REASON,
    ("ambit_map/paths.py", "include/import.py"): _TAXONOMY_LABEL_REASON,
    ("ambit_map/registry.py", "include/import.py"): _TAXONOMY_LABEL_REASON,

    ("ambit_map/dialects/fastapi_pack.py", "app/main.py"):
        _TARGET_REPO_EXAMPLE_REASON,
    ("ambit_map/dialects/fastapi_pack.py", "backend/app/main.py"):
        _TARGET_REPO_EXAMPLE_REASON,
    ("ambit_map/kitdemo.py", "app/main.py"): _TARGET_REPO_EXAMPLE_REASON,

    ("ambitgraph/sample.py", "src/app.py"): _DEMO_FIXTURE_REASON,
    ("ambitgraph/sample.py", "src/reports/weekly.py"): _DEMO_FIXTURE_REASON,
    ("ambitgraph/sample.py", "src/reports/monthly.py"):
        _DEMO_FIXTURE_REASON,

    # WALKTHROUGH.md ships in the wheel (package-data) and narrates
    # these two demo-fixture paths in its own prose.
    ("ambitgraph/WALKTHROUGH.md", "src/reports/monthly.py"):
        _WALKTHROUGH_NARRATION_REASON,
    ("ambitgraph/WALKTHROUGH.md", "src/reports/weekly.py"):
        _WALKTHROUGH_NARRATION_REASON,

    # ambit-mapllm-contract.md ships in the wheel
    # (package-data, the same shape as WALKTHROUGH.md/ambit-map-enrich.md)
    # and its own prose narrates three FIXED (non stage-parameterized)
    # output-tree filenames that have no natural `<stage>` placeholder
    # form the way results/<stage>.json does -- every other concrete
    # path this doc names is a placeholder or a non-path example
    # instead; these three are the genuinely load-bearing exceptions.
    ("ambit_map/ambit-mapllm-contract.md", "map/draft_map.json"):
        _CONTRACT_DOC_OUTPUT_TREE_REASON,
    ("ambit_map/ambit-mapllm-contract.md", "results/symbols.json"):
        _CONTRACT_DOC_OUTPUT_TREE_REASON,
    ("ambit_map/ambit-mapllm-contract.md", "results/edges.json"):
        _CONTRACT_DOC_OUTPUT_TREE_REASON,
}


def _arm2_ok(module_rel: str, token: str):
    """Returns the ALLOWLIST reason itself (a truthy, substantive
    string, >= 40 chars) when the token clears ARM 2 -- None otherwise
    (no entry, or an entry whose reason is empty/too short to be a real
    reason). The reason is READ, not just the key's presence checked --
    returning it (rather than a bare bool) is what lets a caller PRINT
    why a token was accepted, and stops an invalid entry from
    masquerading as a valid one behind a truthy-bool coercion.
    "Exceptions are DATA with reasons" is a promise the code must keep,
    not prose describing an intention nobody checks (a bare membership
    test that never looks at the value would pass an empty-string reason
    exactly like a curated one)."""
    reason = ALLOWLIST.get((module_rel, token))
    if isinstance(reason, str) and len(reason) >= 40:
        return reason
    return None


# ---------------------------------------------------------------------------
# the classifier both the real guard and the self-tests share -- so the
# vacuity check below proves the SAME code path the guard runs, not a
# reimplementation of it.
# ---------------------------------------------------------------------------

def violations(module_rel: str, source: str, payload: set) -> list:
    """(lineno, token) pairs in a .py SOURCE that clear neither arm."""
    out = []
    for lineno, token in find_path_like_tokens(source, filename=module_rel):
        if _arm1_ok(token, payload):
            continue
        if _arm2_ok(module_rel, token) is not None:
            continue
        out.append((lineno, token))
    return out


def text_violations(module_rel: str, text: str, payload: set) -> list:
    """(lineno, token) pairs in a shipped .md file's TEXT that clear
    neither arm."""
    out = []
    for lineno, token in find_path_like_tokens_in_text(text):
        if _arm1_ok(token, payload):
            continue
        if _arm2_ok(module_rel, token) is not None:
            continue
        out.append((lineno, token))
    return out


# ---------------------------------------------------------------------------
# THE GUARD
# ---------------------------------------------------------------------------

def _guard_targets() -> list:
    """The guard's own walk -- every shipped file whose text it reads, as
    (repo-relative posix path, suffix, text). Split out of the guard so
    the .md half of the walk is OBSERVABLE: a mutation that drops
    .md from the suffix filter reds the walk pin below
    (test_the_guards_own_walk_reads_shipped_md_text) instead of silently
    shrinking the guard's coverage back to .py while every test stays
    green."""
    out = []
    for path in _shipped._shipped_paths():
        if path.suffix not in (".py", ".md"):
            continue
        out.append((path.relative_to(REPO).as_posix(), path.suffix,
                    path.read_text(encoding="utf-8")))
    return out


def test_every_shipped_path_like_token_is_honest():
    """Every path-like token in every shipped .py file's non-docstring
    string constants (composition-reconstructed) and every shipped
    .md file's text must resolve inside the DECLARED installed
    payload (ARM 1) or be a curated, reasoned ARM-2 site above.
    shell.py's cockpit-event script token clears only as the curated,
    existence-gated ARM-2 entry above (_EXISTENCE_GATED_REASON), gated on
    the engine's own tree rather than --repo-root; unconditional, it
    reds this test -- see the recorded output at the bottom of this
    file."""
    payload = _payload_relpaths()
    failures = []
    targets = _guard_targets()
    for rel, suffix, text in targets:
        hits = (violations(rel, text, payload) if suffix == ".py"
                else text_violations(rel, text, payload))
        for lineno, token in hits:
            failures.append(f"{rel}:{lineno}  {token!r}")

    assert len(targets) > 5, (
        "only {0} shipped .py/.md files scanned -- the payload walk is "
        "broken, and a passing result here would be meaningless".format(
            len(targets)))

    assert not failures, (
        "path-like token(s) in shipped code (or a shipped .md's own "
        "text) resolve to nothing a customer actually has, and are not "
        "in the ARM-2 ALLOWLIST above:\n  "
        + "\n  ".join(failures)
        + "\n\nEach one must either exist in the DECLARED installed "
          "payload (ARM 1: a package's own .py files, or a "
          "[tool.setuptools.package-data] match), be added to ALLOWLIST "
          "with a written reason of substance (ARM 2), or -- if it is a "
          "genuine bug -- be fixed at the source so it names something "
          "real (ship it, existence-gate its render, or reword the "
          "instruction to what the customer actually has).")


# ---------------------------------------------------------------------------
# vacuity: a guard nobody has seen fail is a guard nobody knows works.
# ---------------------------------------------------------------------------

_PLANTED_VIOLATION_SOURCE = '''
def render_row():
    return "run tools/definitely_not_shipped_thing.py for more detail"
'''

_PLANTED_DOCSTRING_SOURCE = '''
"""A module docstring that mentions tools/never_flagged.py -- this must
never trip the guard; docstrings never reach a customer."""


def helper():
    # a bare-string "comment" statement, mid-function, in the same
    # position a real docstring would occupy for a nested scope:
    "tools/also_never_flagged.py"
    return 1
'''

_PLANTED_LEGITIMATE_SOURCE = '''
def note():
    return "the walkthrough ships at ambitgraph/WALKTHROUGH.md"
'''

# each regex alternative planted and proven IN ISOLATION -- neither
# fixture below satisfies the OTHER alternative, unlike the combined
# fixture above (which satisfies both at once and so cannot pin either
# alone). See the mutation-ladder comment on _TOKEN_RE.
_PLANTED_EXTENSION_ONLY_VIOLATION_SOURCE = '''
def render_row():
    return "see reports/definitely_not_shipped_summary.md for detail"
'''

_PLANTED_PREFIX_ONLY_VIOLATION_SOURCE = '''
def render_row():
    return "open tools/definitely_not_shipped_dir for the checklist"
'''

# one fixture per composition shape -- each satisfied ONLY once the
# extraction reconstructs it; a bare per-Constant scan sees no path-like
# substring in any single node.
_PLANTED_CONCAT_SPLIT_SOURCE = '''
def render_row():
    return "run " + "tools/" + "definitely_not_shipped_concat.py"
'''

_PLANTED_FSTRING_COMPOSE_SOURCE = '''
def render_row(script_name):
    return f"run python tools/{script_name} --type acknowledged"
'''

_PLANTED_FORMAT_COMPOSE_SOURCE = '''
def render_row():
    return "run python tools/{0}".format("definitely_not_shipped_fmt.py")
'''

_PLANTED_PERCENT_COMPOSE_SOURCE = '''
def render_row(name):
    return "run python tools/%s" % (name,)
'''

_PLANTED_PATHJOIN_COMPOSE_SOURCE = '''
from pathlib import Path


def render_row():
    return str(Path("tools") / "definitely_not_shipped_pathjoin.py")
'''

_PLANTED_BACKSLASH_SOURCE = '''
def render_row():
    return "run python tools\\\\definitely_not_shipped_backslash.py"
'''

# the .md half of the walk, planted in PLAIN TEXT -- one token
# per regex alternative, neither inside any Python syntax, so no ast
# exemption can hide them and the text scanner alone must fire.
_PLANTED_MD_VIOLATION_TEXT = '''# A shipped walkthrough

Open tools/definitely_not_shipped_walkthrough_helper.py and follow along;
the summary lands in reports/definitely_not_shipped_summary.md for review.
'''


def test_the_guard_catches_a_planted_violation():
    """A constant naming a pruned/never-shipped path MUST fail -- the
    guard's core promise, proven against a fixture, never against disk."""
    payload = _payload_relpaths()
    hits = violations("fixture/not_a_real_module.py",
                      _PLANTED_VIOLATION_SOURCE, payload)
    assert ("tools/definitely_not_shipped_thing.py"
            in [tok for _, tok in hits]), (
        "the guard failed to catch a planted violation -- it is not "
        "testing anything")


def test_the_guard_catches_a_planted_extension_only_violation():
    """Isolates regex alternative 1 (a segment/segment.EXT token with
    NO folder prefix of tools, docs or tests). Deleting alt-1 alone (leaving only the
    folder-prefix branch) must red THIS test while
    test_the_guard_catches_a_planted_prefix_only_violation stays green."""
    payload = _payload_relpaths()
    hits = violations("fixture/not_a_real_module.py",
                      _PLANTED_EXTENSION_ONLY_VIOLATION_SOURCE, payload)
    assert ("reports/definitely_not_shipped_summary.md"
            in [tok for _, tok in hits]), (
        "alt-1 (extension-ending, no tools/docs/tests prefix) did not "
        "fire on its own isolated fixture")


def test_the_guard_catches_a_planted_prefix_only_violation():
    """Isolates regex alternative 2 (a token prefixed by the tools, docs or
    tests folder, with NO recognized extension). Deleting alt-2 alone (leaving
    only the extension branch) must red THIS test while
    test_the_guard_catches_a_planted_extension_only_violation stays
    green."""
    payload = _payload_relpaths()
    hits = violations("fixture/not_a_real_module.py",
                      _PLANTED_PREFIX_ONLY_VIOLATION_SOURCE, payload)
    assert ("tools/definitely_not_shipped_dir"
            in [tok for _, tok in hits]), (
        "alt-2 (tools/docs/tests-prefixed, no extension) did not fire on "
        "its own isolated fixture")


def test_the_guard_catches_a_planted_violation_in_shipped_text():
    """The walk reads shipped .md text, and without this pin neutering
    find_path_like_tokens_in_text or text_violations would leave every
    other test green. Both regex alternatives planted in plain text must
    fire."""
    payload = _payload_relpaths()
    hits = [tok for _, tok in text_violations("fixture/not_a_real_doc.md",
                                              _PLANTED_MD_VIOLATION_TEXT,
                                              payload)]
    assert "tools/definitely_not_shipped_walkthrough_helper.py" in hits, (
        "the text scanner did not fire on a tools/-prefixed token planted "
        "in shipped .md text")
    assert "reports/definitely_not_shipped_summary.md" in hits, (
        "the text scanner did not fire on an extension-ending token "
        "planted in shipped .md text")


def test_the_guards_own_walk_reads_shipped_md_text():
    """The other half: the REAL walk must visit shipped .md files.
    Dropping .md from the suffix filter would leave the fixture pin above
    green while the guard silently stopped reading WALKTHROUGH.md -- the
    one shipped text file that repeats customer-visible prose."""
    targets = _guard_targets()
    md = {rel for rel, suffix, _text in targets if suffix == ".md"}
    assert "ambitgraph/WALKTHROUGH.md" in md, (
        "the guard's walk no longer reads the shipped walkthrough's text")
    assert any(suffix == ".py" for _rel, suffix, _text in targets), (
        "the guard's walk no longer reads shipped .py sources")


def test_the_guard_does_not_fire_on_docstrings_or_bare_string_statements():
    """A literal that never reaches output (module docstring, or a bare
    string statement standing in comment position) must never be flagged
    -- proves the docstring/bare-expr exemption actually works, not just
    that it is written."""
    payload = _payload_relpaths()
    hits = violations("fixture/not_a_real_module.py",
                      _PLANTED_DOCSTRING_SOURCE, payload)
    assert hits == [], (
        "the guard fired on a docstring or a bare-expression string "
        "statement -- neither ever reaches a customer")


def test_the_guard_passes_a_genuine_payload_reference():
    """ARM 1 itself must actually let something through, or the guard is
    unusable (every real reference would need an ARM-2 carve-out)."""
    payload = _payload_relpaths()
    hits = violations("fixture/not_a_real_module.py",
                      _PLANTED_LEGITIMATE_SOURCE, payload)
    assert hits == [], (
        "a token naming a file that genuinely ships (ambitgraph/"
        "WALKTHROUGH.md) was flagged -- ARM 1's payload match is broken")


# --- composition-aware extraction, one pin per shape ------------------------

def test_the_guard_catches_a_split_concatenation():
    payload = _payload_relpaths()
    hits = violations("fixture/not_a_real_module.py",
                      _PLANTED_CONCAT_SPLIT_SOURCE, payload)
    assert ("tools/definitely_not_shipped_concat.py"
            in [tok for _, tok in hits]), (
        "a token split across '+' concatenation escaped the guard")


def test_the_guard_catches_an_fstring_interpolation_split():
    payload = _payload_relpaths()
    hits = violations("fixture/not_a_real_module.py",
                      _PLANTED_FSTRING_COMPOSE_SOURCE, payload)
    assert any(tok.startswith("tools/") for _, tok in hits), (
        "an f-string interpolation ('tools/{script_name}') escaped the "
        "guard -- the exact one-keystroke refactor of the founding "
        "violation the adversarial finding demonstrated")


def test_the_guard_catches_a_format_call_split():
    payload = _payload_relpaths()
    hits = violations("fixture/not_a_real_module.py",
                      _PLANTED_FORMAT_COMPOSE_SOURCE, payload)
    assert ("tools/definitely_not_shipped_fmt.py"
            in [tok for _, tok in hits]), (
        "a token split across a .format() call escaped the guard")


def test_the_guard_catches_a_percent_format_split():
    payload = _payload_relpaths()
    hits = violations("fixture/not_a_real_module.py",
                      _PLANTED_PERCENT_COMPOSE_SOURCE, payload)
    assert any(tok.startswith("tools/") for _, tok in hits), (
        "a token split across %-formatting escaped the guard")


def test_the_guard_catches_a_path_join_split():
    payload = _payload_relpaths()
    hits = violations("fixture/not_a_real_module.py",
                      _PLANTED_PATHJOIN_COMPOSE_SOURCE, payload)
    assert ("tools/definitely_not_shipped_pathjoin.py"
            in [tok for _, tok in hits]), (
        "a token split across a Path(...)/... join escaped the guard")


def test_the_guard_catches_a_backslash_separated_token():
    payload = _payload_relpaths()
    hits = violations("fixture/not_a_real_module.py",
                      _PLANTED_BACKSLASH_SOURCE, payload)
    assert ("tools/definitely_not_shipped_backslash.py"
            in [tok for _, tok in hits]), (
        "a backslash-separated token escaped the guard -- backslashes "
        "must normalize to '/' before matching")


def test_the_guard_does_not_flood_on_ordinary_runtime_path_arithmetic():
    """The other half of the composition policy in `_compose`: a Path
    join rooted at a RUNTIME
    variable (the exact shape cli.py's own engine-root/repo-root
    computation uses) must NOT produce a PLACEHOLDER-polluted token --
    that would flood the guard with noise for ordinary path arithmetic
    that never reaches a customer as text."""
    payload = _payload_relpaths()
    source = '''
def resolve(repo_root):
    return (repo_root / "tools" / "cockpit_event.py").exists()
'''
    hits = violations("fixture/not_a_real_module.py", source, payload)
    assert hits == [], (
        "a Path join with an unresolvable (variable) root produced a "
        "token -- Path-join composition must require FULL resolution, "
        "never fall back to a PLACEHOLDER the way f-strings/'+' do")


# --- ARM 1 is declaration, not directory presence ---------------------------

def test_arm1_requires_declaration_not_mere_directory_presence(tmp_path):
    """A file merely SITTING inside a declared package's directory must
    NOT pass ARM 1 -- only the package's own .py files and whatever
    [tool.setuptools.package-data] actually matches. A real wheel build
    shows a directory-presence guard wrong: it clears a planted
    undeclared .md/.json that the built wheel provably does not
    contain."""
    pkg = tmp_path / "pkgname"
    pkg.mkdir()
    (pkg / "mod.py").write_text("x = 1\n", encoding="utf-8")
    (pkg / "WALKTHROUGH.md").write_text("declared\n", encoding="utf-8")
    (pkg / "PLANTED_PROBE.md").write_text("undeclared\n", encoding="utf-8")
    (pkg / "planted_probe.json").write_text("{}\n", encoding="utf-8")

    paths = _payload_paths(tmp_path, ["pkgname"],
                           {"pkgname": ["WALKTHROUGH.md"]})
    rels = {p.relative_to(tmp_path).as_posix() for p in paths}

    assert "pkgname/mod.py" in rels, "a declared package's own .py file " \
        "must be payload"
    assert "pkgname/WALKTHROUGH.md" in rels, "a declared package-data " \
        "match must be payload"
    assert "pkgname/PLANTED_PROBE.md" not in rels, (
        "a file merely sitting in a package directory passed as payload "
        "-- ARM 1 must require DECLARATION (package-data), not directory "
        "presence")
    assert "pkgname/planted_probe.json" not in rels, (
        "same bug, a second undeclared suffix -- ARM 1 must require "
        "DECLARATION, not directory presence")


def test_walkthrough_and_enrich_doc_are_real_declared_payload():
    """The two ARM-2 "legal precedent" files (WALKTHROUGH.md,
    ambit-map-enrich.md) must genuinely clear ARM 1 under the real,
    declaration-only payload -- they are the whole reason ARM 2's copy-beside
    precedent exists to name."""
    payload = _payload_relpaths()
    assert "ambitgraph/WALKTHROUGH.md" in payload
    assert "ambit_map/ambit-map-enrich.md" in payload


# --- allowlist reasons are a mechanism, not prose ----------------------------

def test_every_allowlist_reason_is_substantive():
    """'Exceptions are DATA with reasons' is a promise only if
    something reads the reason. An empty (or too-short) string must
    never silently pass as a curated ARM-2 entry."""
    for key, reason in ALLOWLIST.items():
        assert isinstance(reason, str) and len(reason) >= 40, (
            f"{key!r}'s ALLOWLIST reason is not a substantive string "
            f"(>= 40 chars): {reason!r}")


def test_an_empty_reason_does_not_clear_arm_2():
    """An allowlist entry with an empty reason must be REJECTED, not
    accepted like a curated one -- a bare membership test that never
    reads the value would accept it."""
    assert _arm2_ok("ambitgraph/shell.py", "tools/cockpit_event.py"), (
        "sanity: the real curated entry must still clear ARM 2")
    saved = dict(ALLOWLIST)
    try:
        ALLOWLIST[("ambitgraph/shell.py", "tools/anything_at_all.py")] = ""
        assert not _arm2_ok("ambitgraph/shell.py",
                            "tools/anything_at_all.py"), (
            "an empty-reason allowlist entry was accepted -- the "
            "discipline the docstring promises catches nothing")
    finally:
        ALLOWLIST.clear()
        ALLOWLIST.update(saved)


# ---------------------------------------------------------------------------
# the binding block, rendered from a seeded repo_root.
#
# An install smoke test's scratch dir has none of the canon files, so
# shell.py's "Changes that bind you" binding block never renders there --
# structurally invisible to that instrument. This test SEEDS a scratch
# repo_root with both canon files so cli.py's build_cockpit_html /
# _library_assets call path actually renders the block under test, then
# asserts the rendered HTML never names a file absent from that same
# repo_root.
# ---------------------------------------------------------------------------

def test_seeded_repo_root_binding_block_never_names_an_absent_file(tmp_path):
    """A binding block whose acknowledge instruction names
    the cockpit-event script unconditionally, while this repo_root does not
    have it, is exactly the honesty bug the guard above catches at the
    source-text level, proven at the RENDERED-HTML level too. This
    repo_root also has no tools/; the engine-tree probe is pointed at it
    here, since the default probe reads the engine checkout the suite runs
    from -- which may carry the cockpit-event script, so the default alone
    would not distinguish the gate.
    The `test_the_seeded_cockpit_event_probe_pins_both_branches` and
    `test_repo_root_never_affects_the_cockpit_event_gate` tests below
    pin both gate branches and the engine-tree root directly; this one
    pins the RENDERED HTML never naming a file absent from the rendered
    repo_root's OWN canon files."""
    from ambitgraph.cli import build_cockpit_html

    repo_root = tmp_path / "scratch_repo"
    repo_root.mkdir()
    (repo_root / "AGENTS.md").write_text("practices canon\n",
                                         encoding="utf-8")
    (repo_root / "README.md").write_text("orientation / manual\n",
                                         encoding="utf-8")
    runs_dir = tmp_path / "runs"
    runs_dir.mkdir()

    html, runs, events = build_cockpit_html(
        runs_dir, repo_root=repo_root,
        cockpit_event_probe_base=repo_root)

    assert 'data-panel="overview.binding"' in html, (
        "the seeded fixture did not make the binding block render -- the "
        "blind-spot this test exists to close is not actually closed")
    assert "cockpit_event.py" not in html, (
        "the rendered Cockpit names tools/cockpit_event.py even though "
        "this repo_root does not contain it -- the same honesty bug the "
        "source-text guard above catches, now visible in the actual "
        "rendered page a wheel customer would see")


def test_the_seeded_cockpit_event_probe_pins_both_branches(tmp_path):
    """BOTH branches of the existence gate are proven under test --
    present -> the instruction renders; absent -> it does not. Hardwiring
    cockpit_event_available either way (a mutation no other targeted test
    catches, since nothing else exercises the integration between cli.py's
    computation and a seeded True case) must red one of these two."""
    from ambitgraph.cli import build_cockpit_html

    repo_root = tmp_path / "repo"
    repo_root.mkdir()
    (repo_root / "AGENTS.md").write_text("practices canon\n",
                                         encoding="utf-8")
    (repo_root / "README.md").write_text("orientation\n", encoding="utf-8")
    runs_dir = tmp_path / "runs"
    runs_dir.mkdir()

    present_base = tmp_path / "engine_with_script"
    (present_base / "tools").mkdir(parents=True)
    (present_base / "tools" / "cockpit_event.py").write_text(
        "# stand-in\n", encoding="utf-8")

    absent_base = tmp_path / "engine_without_script"
    absent_base.mkdir()

    html_present, _, _ = build_cockpit_html(
        runs_dir, repo_root=repo_root,
        cockpit_event_probe_base=present_base)
    html_absent, _, _ = build_cockpit_html(
        runs_dir, repo_root=repo_root,
        cockpit_event_probe_base=absent_base)

    assert "cockpit_event.py" in html_present, (
        "the present branch never rendered the command -- hardwiring "
        "cockpit_event_available to False would pass every prior test "
        "and this one catches it")
    assert "cockpit_event.py" not in html_absent, (
        "the absent branch still rendered the command -- hardwiring "
        "cockpit_event_available to True would pass every prior test "
        "and this one catches it")


def test_repo_root_never_affects_the_cockpit_event_gate(tmp_path, monkeypatch):
    """--repo-root is a canon-docs pointer, never the existence-gate
    root. A checkout developer who points the Library at somebody else's
    project (no tools/ there) must still see their own dev tooling
    referenced, because the gate reads THIS engine's own tree, not
    --repo-root. The engine's own tree is stood in for by a tmp folder
    that carries the cockpit-event script, put where the production default
    looks (cli._cockpit_event_probe_base, read at call time), so the test
    holds the same on a checkout that has the script and on one that does
    not; repo_root is pointed at a customer project that has no tools/."""
    import ambitgraph.cli as cli
    from ambitgraph.cli import build_cockpit_html

    engine_tree = tmp_path / "engine_checkout"
    (engine_tree / "tools").mkdir(parents=True)
    (engine_tree / "tools" / "cockpit_event.py").write_text(
        "# stand-in\n", encoding="utf-8")
    monkeypatch.setattr(cli, "_cockpit_event_probe_base", lambda: engine_tree)
    assert cli._cockpit_event_available(), (
        "the stand-in engine tree does not carry the script -- the gate's "
        "present branch is not what this test reads")

    customer_root = tmp_path / "customer_project"
    customer_root.mkdir()
    (customer_root / "AGENTS.md").write_text("their own canon\n",
                                              encoding="utf-8")
    (customer_root / "README.md").write_text("their own readme\n",
                                              encoding="utf-8")
    runs_dir = tmp_path / "runs"
    runs_dir.mkdir()

    html, _runs, _events = build_cockpit_html(runs_dir,
                                              repo_root=customer_root)

    assert "cockpit_event.py" in html, (
        "pointing --repo-root at a project without tools/cockpit_event.py "
        "made the engine's OWN dev tooling disappear from the page -- "
        "the gate must read the engine's own tree, never --repo-root")


# ---------------------------------------------------------------------------
# WHAT THE RED LOOKS LIKE, run against shipped code whose shell.py names
# the cockpit-event script unconditionally:
#     py -m pytest -q tests/test_payload_references.py
#
# FAILED tests/test_payload_references.py::test_every_shipped_path_like_token_is_honest
# AssertionError: path-like token(s) in shipped code resolve to nothing a
# customer actually has, and are not in the ARM-2 ALLOWLIST above:
#   ambitgraph/shell.py:2381  '<cockpit-event script path>'
#
# Each one must either exist in the installed payload (ARM 1), be added to
# ALLOWLIST with a written reason (ARM 2), or -- if it is a genuine bug,
# like shell.py's cockpit-event script line -- be fixed at the source so
# it names something real (ship it, existence-gate its render, or reword
# the instruction to what the customer actually has).
# assert not failures
#
# FAILED tests/test_payload_references.py::test_seeded_repo_root_binding_block_never_names_an_absent_file
# AssertionError: the rendered Cockpit names the cockpit-event script even
# though this repo_root does not contain it -- the same honesty bug the
# source-text guard above catches, now visible in the actual rendered page
# a wheel customer would see
# assert 'cockpit_event.py' not in '<!doctype h...dy>\n</html>'
#   'cockpit_event.py' is contained here:
#     ...hon <cockpit-event script> --type acknowledged --asset <canon file>...
#
# (test_every_shipped_path_like_token_is_honest and
# test_seeded_repo_root_binding_block_never_names_an_absent_file red; the
# vacuity self-tests -- planted violation caught, docstring/bare-expr
# exempted, genuine payload reference passed -- stay green either way).
# Existence-gating shell.py's render on the engine tree's own
# cockpit-event script turns both reds green without this file changing.
#
# Each other guard in this file reds against code lacking what it pins:
# a directory-presence ARM 1 clears a planted undeclared .md; a
# per-Constant scan returns empty violations lists for the composition
# fixtures above; the single combined fixture survives deleting either
# _TOKEN_RE alternative; the seeded-probe/repo-root tests fail against code
# gated on the resolved repo root.
# ---------------------------------------------------------------------------
