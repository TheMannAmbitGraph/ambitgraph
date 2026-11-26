# QUICKSTART — from zero to a reviewed merge proposal

Audience: an engineer who has never seen AmbitGraph. Time: ~15 minutes on
the bundled sample repo. Every AmbitGraph command runs locally. Unlike the
map in the README, this path's scan has LLM stages: each one pauses for you
to run it in your own assistant session, and that session is what reads
your code and spends tokens (DATA-FLOW.md says exactly what it is given).
The scan itself NEVER writes into the repository it reads — that is
enforced in code, not by convention. Git, which the scan asks for the file
list, can still run a program that the repository's own git settings name,
and that program can write anywhere (DATA-FLOW.md, first section).

## 0. Install and check

```
pip install -e .
ambit doctor
```

Run the first line inside a checkout of the AmbitGraph source (the unpacked
source archive is one); if `ambit --version` already answers, the package is
installed and you can skip it.

Python 3.11+. The install brings PyYAML and the `ambit` command. `doctor`
prints one OK / WARN / FAIL line per requirement, names the exact fix for
anything non-OK, and ends with ``ready: `ambit scan <your-repo>` will run.``

Run every command in this guide from the directory where you want your
artifacts created — the folder you hand `make(...)` below and every path
flag (`--out`, `--scan`, `--runs`, `--repo`) are relative to your working
directory, not to the checkout (`sample/` and `scans/` will appear
where you stand, and the merge in section 5 writes into `sample/` itself).

## 1. A repository to scan

Use your own, or write the bundled sample — a tiny billing service in
which two report modules quietly grew the same copy-pasted helper. The
sample ships inside the installed package, so this works from any folder:

```
python -P -c "from ambitgraph.sample import make; make('sample')"
```

`-P` keeps Python from loading modules out of the folder you stand in:
without it, a file there named like a module the tool imports would run in
its place (DATA-FLOW.md, "What the tool runs").

## 2. Scan (the pause-and-resume dance)

First, if you want a cost preview before spending anything:

```
ambit estimate sample
```

That prints a MODELED dollar band — the file census (how many files the
scan would read, and how many bytes) times fixed per-byte token rates and a
dated price table, both built into the tool; add `--batch` to model the
halved batch price. Nothing is spent; it is a pre-scan model, not a bill.
The scan itself also prints this band once, at the first paid stage.

Then run the scan:

```
ambit scan sample --out scans/sample
```

The scan is a resumable state machine over the `--out` directory (which must
sit outside the folder you scan — the scan refuses otherwise). Deterministic
stages run immediately. Each LLM stage PAUSES with exit 3 and prints the
three steps to advance:

1. run the emitted workflow script (`scans/sample/pending/<stage>.workflow.js`)
   in a Claude Code session — the Workflow tool, passing
   `{scriptPath: "<the printed path>"}`;
2. harvest the run's journal:
   `ambit harvest <stage> --scan scans/sample --journal <transcriptDir>/journal.jsonl`
   (the Workflow run's result names its transcript directory);
3. re-run the same scan command — it advances to the next stage.

What your assistant session is given: the extract script lists every file
the scan admitted and tells the agent to read each one in full, so those
files' whole text reaches your assistant's model. The scan admits the
files git tracks that have a code extension on its list (`.py`, `.js`,
`.sql` and the like), up to 400,000 bytes each, outside folders such as
`node_modules` and `vendor`; when git is missing, fails or lists no file
there, it takes every such file in the folder, untracked and ignored ones
included. It leaves out secret-shaped files (`.env`, keys, credentials) by
name.
DATA-FLOW.md lists what each stage gives your assistant, what is kept out,
and the two ways around that name filter.

Repeat until `scan complete:` (exit 0). Stage order on the sample:
extract → cluster → roles — then suggest, but ONLY if the scan's
ratification queue has open items; a run whose queue comes out empty
completes right after roles, and that is normal. The draft map lands at
`scans/sample/map/draft_map.json`.

## 3. The Cockpit

```
ambit cockpit --runs scans
```

Open `scans/cockpit.html` in a browser. It is a self-contained page:
everything it shows is read from disk when it is built, it loads nothing
from elsewhere, and it saves a file only as a download you click. A
`portal.json` beside the runs can make it reload itself and add links that
open other sites when clicked. The file itself carries your scan's
findings, file paths and the signatures and doc comments of the scanned
code, so share it as you would the scan folder. The rail has seven
screens: Overview | Audits | Finances | Library, plus three
designed-later screens (Permissions, Manager, Tasks) that each say plainly
what will live there. For this guide you need only Audits:
**Audits → Scans** is the run inventory plus the map-as-audit;
**Audits → Ratify** is the ruling queue.

## 4. Ratify — the human authority step

In Audits → Ratify: rule items yourself, or press **"Compose the accept-all
rulings file"** (your explicit picks are never overridden).
Either way a rulings file downloads, named after the run — the Accept-All
artifact is `rulings-<run>-accept-all.json` (on the sample:
`rulings-sample-accept-all.json`). Ingest it:

```
ambit ratify --scan scans/sample --rulings <downloads>/rulings-sample-accept-all.json
```

This writes `scans/sample/map/ratified_map.json` — the authoritative map.
An accept-all export additionally pins one open work task in
`scans/tasks.json`: each accepted cluster with the file:line of each copy,
and an instruction for your IDE assistant to run `ambit tasks` and then
`ambit merge` for each item. Those merges run your repository's code once
`--execute` is given (section 5), and an assistant following the task can
add that flag itself, so tell it whether it may. Read it back:

```
ambit tasks --runs scans
```

## 5. A merge proposal

The sample surfaces TWO duplication clusters — that is by design; real
repos rarely hand you exactly one finding. The one to merge is the planted
copy-paste pair: `build_summary`, spanning `src/reports/weekly.py` and
`src/reports/monthly.py` at similarity 1.0 (`dup001` on a fresh scan). The
smaller cluster is a near-match between the two window helpers — a
judgment call a real team would defer. Cluster ids are in the Cockpit
(Audits → Scans → the map) and in `scans/sample/results/duplication.json`.
Propose the consolidation:

```
ambit merge --scan scans/sample --cluster <id> --repo sample
```

The merge follows the four-step safety sequence: characterize first, never
proceed red, restore on failure, and the artifact SHOWS each step with its
evidence. Step 0 pauses exactly like the scan: it emits
`characterize.workflow.js`; run it the same way, then re-run the merge
command adding `--journal <transcriptDir>/journal.jsonl --execute`. That
script carries, inside itself, the whole function being merged plus every
import line and module-level assignment it reads (values included), for
your assistant to propose sample inputs from. It is written without
`--execute`, into `scans/sample/merge-<id>/pending/`, and stays there
until the merge succeeds.

```
ambit merge --scan scans/sample --cluster <id> --repo sample --journal <transcriptDir>/journal.jsonl --execute
```

Things to know before you run it:

- It **runs the scanned repo's own code** on your machine — the
  characterization step executes each copy to pin its behavior, inside
  AmbitGraph's own process with Python's real builtins and real imports,
  and again under pytest — so a Python merge refuses to proceed without an
  explicit `--execute`. It also refuses a cluster no human has ratified,
  unless you pass `--demo`. Run it only on a repo you trust; a hostile
  repo's code would execute with your privileges. (No OS-level sandbox
  wraps that execution, and there is no time limit.)
- With `--parameterized`, the merge writes its proposal, including the
  full shared code, into `scans/sample/parameterize-<id>/` before anyone
  has ratified it, and with `--execute` it already runs each copy then,
  inside AmbitGraph's own process, with stand-ins (stubs) for the names the
  copy reads from its module. Python's builtins and anything the copy
  imports itself are real, so this run, made before anyone has ratified
  the proposal, can do whatever the code does.
- A cluster made only of JSP pages takes another path: it needs no
  `--execute` and runs no copy of the code itself. It edits the pages
  and writes one shared include fragment straight into the working copy
  (and may edit `web.xml`), and puts them back if the byte-for-byte proof
  fails. `--jsp-compile-gate <command>` runs the command you name there,
  also without `--execute`, so a compile script that lives in the repo
  runs the repo's own code.
- The characterization gate runs **pytest** in your environment — the one
  requirement beyond step 0. It runs in your working copy, so it also
  loads that repo's pytest configuration and `conftest.py` files.
  `ambit doctor` warns if pytest is missing; `pip install pytest` fixes it.
- **What "green" covers**: the gate proves the pinned characterization
  tests — it does not run your repo's own test suite or entrypoints.
  Before accepting the change set, run whatever normally proves your repo
  healthy; the patch is one revert away if anything disagrees.

- This step WRITES into your repo copy — a characterization test under
  `tests_ambit/`, which holds what your code returned or raised on the
  sample inputs, and, on green, the proposed consolidation: a new
  `ambit_shared_<id>.py` beside the first copy, and every copy rewritten to
  import it. The test and the shared file are each written over any file of
  the same name. Those are the writes the merge makes itself; pytest leaves its usual cache files there,
  and your code writes whatever it writes when it runs. On a red step it
  restores every CODE file it touched and deletes the shared file, even one
  that was there before the merge; the characterization test itself stays
  in `tests_ambit/` for your inspection either way. Cluster ids restart at
  `dup001` on a fresh scan, so check first that no `ambit_shared_<id>.py`
  of an earlier merge sits there.
- The reviewable change set (report + patch, which hold the merged code)
  lands in `scans/sample/merge-<id>/` — nothing is pushed or deployed
  anywhere. Each attempt first deletes the report and patch of an earlier
  one there, and a success deletes its `pending/` folder, so a `--out` you
  give the merge should name a folder used for nothing else.

### What the merge refuses — the honest limit list

The merge consolidates a narrow, provable shape and refuses everything else in
plain words, naming the site and the reason. Refusing is the safe
direction: a merge that should not have happened is the defect this
product cannot recover from, so whatever it cannot PROVE, it declines.
The same list is in `ambitgraph/merge.py`'s module docstring. A limit
named here is a limit the code enforces.

- **drifted copies** — the bodies differ by more than their own names. The
  merge consolidates byte-identical bodies only; drifted copies need a human to
  adapt them first.
- **renamed copies** — the copies are identical after a systematic
  renaming (of parameters and locals, or of the free names they
  reference: names a body reads from outside itself). The merge's
  automatic path never merges them. Copies that differ only in parameter
  or local names are measured and reported, and no command merges them: a
  renamed parameter is a caller-visible keyword name. Copies of an
  undecorated `async def`, all in one directory, that differ in a few free
  names can instead go through `--parameterized`: it writes a proposal and
  applies it only after a human has ratified that proposal. For any other
  shape it refuses, and says why.
- **mixed shapes** — one site is a class and another is a function. They
  are not one unit, and saying so is honester than blaming the copies for
  drifting.
- **anchors that are not top-level** — a nested function, a closure, or a
  prose anchor that resolves to nothing at module level.
- **ambiguous anchors** — one name bound to two units in the same file (a
  version-gated pair, say) with nothing that settles which is meant. The
  merge refuses rather than guess.
- **files this Python cannot read** — a file using syntax newer than the
  interpreter you are running it on, or one that is not valid UTF-8.
- **free names that are not portable** — a name the body reads is bound
  differently at each site. This is the strongest wall in the set: four
  byte-identical copies whose sites each bind their own constant are four
  different behaviors wearing one text.
- **class-level state that is not provably immutable** — hoisting two
  classes into one merges their class-level objects too, so a mutation at
  one site would leak to the other. The merge proves immutability only for
  constants, tuples of them, and `+`/`-`/`~`/`not` over them; anything it
  cannot prove, it refuses.
- **class bodies that write into an object the class does not own** — a
  class body doing `sys.registry = []` performs that write once per site
  today and once, shared, after a hoist.
- **mutable parameter defaults** — Python evaluates a default once, at
  `def` time, and stores it on the function object itself; hoisting would
  share one mutable default across every site.
- **cross-package hoists that could close an import cycle** — when the
  shared unit would have to import back into a member's own package while
  every member imports the shared unit, the merge cannot prove no cycle closes,
  so it refuses rather than ship an `ImportError`.
- **import paths that are not valid Python** — copies spanning
  directories one of whose names is not a Python identifier: no import
  line would resolve where it lands.
- **class bodies the stub run cannot characterize** — a class body
  carrying a `for`, `while`, `with`, `try` or bare-call statement, or a
  nested class. The merge exercises one class body; anything it cannot exercise
  would ride along unproven.
- **decorators and annotations evaluated at def time** — characterization
  runs your function alone, without importing the module it sits in, so a
  decorator or annotation naming something only the site module defines
  cannot be resolved. The merge refuses rather than pin behavior it never
  ran.
- **copies that do not behave the same** — every copy runs on the sampled
  inputs, and the moment two disagree the merge stops. That is the
  four-step sequence working, not failing. The refusal prints what each
  copy returned or raised, which can carry whatever your code read, and an
  assistant running the merge for you sees it.

## 6. Plug the gate into your IDE assistant (optional)

The gate is an MCP server your coding assistant queries BEFORE generating
code: it resolves "I'm about to build X" against the ratified map and
answers REUSE (the unit exists — call it), UNMAPPED (generate and
disclose), or CONTESTED (a human rules first). It reads your scan
artifacts only, never your source files — no LLM inside it, no network
port (it talks to your assistant over standard input and output), and its
one write is the append-only `map/disclosures.jsonl`. Its answers, drawn
from the map, include the repository's path on your machine; your
assistant passes them on to its own model provider.

Install the optional dependency once (from your checkout):

```
pip install -e ".[gate]"
```

(On an installed package, `pip install "mcp>=1.2,<2"` brings the same thing.)

Then register the server with your assistant (swap the path for your scan
directory):

- **Claude Code**
  `claude mcp add ambit-gate -- ambit gate serve --scan C:/path/to/scans/sample`
- **Cursor** — add to `.cursor/mcp.json`:
  `{"mcpServers": {"ambit-gate": {"command": "ambit", "args": ["gate", "serve", "--scan", "C:/path/to/scans/sample"]}}}`
- **VS Code / Copilot** — add the same command/args entry to `.vscode/mcp.json`
  under `"servers"`.

The assistant then sees four tools — `resolve_intent`, `lookup_unit`,
`map_summary`, `disclose_new_unit` — and the server's own instructions
tell it when to call them. Every call re-reads the artifacts, so a
ratification you make mid-session changes the very next answer.

### The CI half: fail undisclosed regeneration

`ambit gate check` inspects the changed code and FAILS when an added
block re-creates a mapped unit (fingerprint match at the scan's own
duplication threshold) without a disclosure. A disclosed re-creation
passes with a note — the check enforces honesty, not taste. No LLM, no
network connection of its own (DATA-FLOW.md says when git may fetch, and
which programs a repository's git settings can make git run), no extra
dependency:

```
ambit gate check --scan C:/path/to/scans/sample --repo . --base origin/main
```

In CI, `--scan` must name a scan folder that is on the runner, for example
one committed to the repository; that folder holds paths and text from your
code (DATA-FLOW.md, "Writes").

GitHub Actions steps (after installing the wheel) — the checkout must
fetch the base branch, or `origin/<base>` does not exist on the runner:

```yaml
- uses: actions/checkout@v4
  with:
    fetch-depth: 0            # the default shallow checkout has no base ref
- name: AmbitGraph gate — no undisclosed regeneration
  run: ambit gate check --scan scans/sample --repo . --base "origin/${{ github.base_ref }}"
```

Exit `0` = clean or fully disclosed; exit `2` = undisclosed regeneration,
each finding printed as `[UNDISCLOSED] file:lines regenerates <unit>` with
its similarity, or the check could not run (an `error:` line says why, for
example a base that does not exist; with no `git` on the PATH, Python's own
error message ends the command instead, with exit `1`); exit `3` = nothing
undisclosed was found, but the check could not verify everything — a
mapped unit it could not fingerprint at the
base or could place only by a substring match, or a changed file it did not
read, each counted in a `WARNING:` or `UNCHECKED:` line that names up to
five of them (re-scan, or make the file readable, and run it again).
A disclosure is a **reviewable claim, not a bypass**: the check prints the
covering text under each disclosed finding so reviewers judge it — the
gate's job is making SILENT regeneration impossible.

**Honest limit:** detection is lexical, not semantic — a copy or a
lightly-edited one is caught; a **wholesale identifier rename** (every
name changed, the exact same logic) is not, because the token stream
changes too much to match. That is inherent to this fast, deterministic,
no-LLM detector, not a bug to file. The prompt-time half above
(`resolve_intent`) does not share this gap — it reads natural-language
descriptions, not code tokens, so an assistant that asks first still gets
an honest answer regardless of how it would rename things.

## Exit codes

`0` done · `2` refused, with a plain-sentence reason printed · `3` an LLM
stage is pending, and the printout says exactly what to run next.

Four commands add a meaning of their own: `ambit doctor` exits `1` when a
check FAILs; `ambit gate check` exits `3` when it could not verify
everything, and `1` when `git` is not on the PATH (above); and `ambit map`
and `ambit mapllm` exit `1` with `--status` when no map is running for the
repository, and with `--stop` when the running map refuses the stop.

An error the tool does not handle ends the command with Python's own error
message and exit `1`.
