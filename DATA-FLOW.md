# DATA-FLOW.md — where your code and data go

This page says what AmbitGraph sends, runs and writes, and where each goes.
The first two sections answer the two short questions; the rest is detail.

## Can your code leave this machine, and when?

AmbitGraph holds no API key and never calls a model itself. Your code and
data reach a model only through an assistant you run yourself:

1. **You run a workflow script it wrote**, a `.workflow.js` file for your
   own assistant session. `ambit scan` (unless `--deterministic`),
   `ambit mapllm` and `ambit merge` at its step 0 write them, and
   `ambit map` leaves one in each run folder. The scan's extract stage
   tells your assistant to read every file the scan admitted, in full; the
   merge's step 0 script carries the function being merged inside itself.
   Your assistant sends what it reads to its model provider. Nothing is
   sent unless you run a script, or hand your assistant the explain stage's
   task files.
2. **An IDE assistant you registered asks the gate** (`ambit gate serve`)
   and passes its answers, drawn from the map, to its own model provider.
3. **You paste what the Cockpit copies, or an assistant runs commands for
   you.** The copy buttons only fill your clipboard. An assistant running
   `ambit merge`, `ambit tasks` or `ambit mds apply` sees what they print,
   and can add `--execute` to `ambit merge` itself, since the command
   prints that flag as the next step.

Apart from that, AmbitGraph's own code connects only to its own server on
127.0.0.1. Other ways something can reach another machine while you use it:

- `ambit merge --execute` runs your repository's code, and pytest with your
  `conftest.py` files and every installed pytest plugin; `--jsp-compile-gate`
  runs the command you name without `--execute`, and it may be a script
  from your repository. Any of these can connect anywhere you can.
- Git can run a program the repository's own git settings name, such as a
  `core.fsmonitor` command, whenever AmbitGraph runs git (`ambit scan`,
  `estimate`, `map`, `mapllm`, `demo`, `gate check`). `git clone` copies no
  such setting, but a repository folder handed to you with its `.git`
  folder keeps them: run
  `git --no-pager -C <folder> config --list --show-scope --show-origin`
  from outside it before a scan, and read the lines that start with `local`
  or `worktree` (`--no-pager` keeps git from starting the pager that
  folder's settings name).
- `python -m ambitgraph` or `python -c` started inside a folder, and any
  command when `PYTHONPATH` holds a relative or empty entry, can run a file
  there named like a module the tool imports ("What the tool runs").
- In a partial clone, `ambit gate check` can make git download missing
  contents from your remote; a path on a network share is read and written
  over the network.

## What does this tool run and write?

- **The scan itself runs none of your code** (git and Python can: first
  section). It reads files as text and runs two local git commands.
- **Of AmbitGraph's commands, only `ambit merge` runs your repository's
  code** (git and Python can too: first section): a Python merge only with
  `--execute` (with `--parameterized`, before anyone has ratified the
  proposal); a JSP merge runs the `--jsp-compile-gate` command you name,
  with no `--execute` (last section).
- **Writes into a repository come from `ambit merge` and
  `ambit mds apply`**, plus whatever pytest, your code and your compile
  command write. Other commands write there only where you point them (an
  `--out`, `ambit demo` or `ambit doctor` run inside it, a scan or runs
  folder kept there); `ambit scan`, `ambit map` and `ambit mapllm` refuse
  an output folder inside the folder they scan.
- **Everything else** goes to the scan's output folder, the map's folder,
  the Cockpit page and a few small files ("Writes"); many hold text from
  your code. `ambit scan` deletes results it rebuilds and explain task
  files it replaces, the map its older `run-*` folders, and `ambit merge`
  its earlier report, patch and `pending/` folder and, on a failed step,
  the shared file it wrote.

## What each workflow script gives your assistant

Each stage of a scan that needs a model pauses (exit 3) and leaves its
script in the scan's `pending/` folder for you to run in your assistant
session. Every scan stage's script carries absolute paths on your machine,
which usually include your user name, and every stage runs before any human
ratification (your ruling on the draft map, recorded with `ambit ratify`).

- **extract** lists every file the scan admitted, or only the changed ones
  on a `--baseline` re-scan that can reuse the baseline's answers, and
  tells the assistant to read each one in full, with any `domain_notes`
  from your config.
- **cluster, roles, vocab, ownership and suggest** hand over unit names (a
  unit is a function, class or other definition the map names) with the
  short hints and evidence lines the extract answers wrote, which can quote
  your code; the vocabulary or areas you declared (in your config or with
  `ambit scan --vocab`); and, for suggest, the file:line of every duplicate
  copy. All but cluster also tell or let the assistant open your files.
- **explain**, when the config turns `explain_capture` on, points the
  assistant at task files that quote your code (next section).
- **characterize**, `ambit merge`'s step 0, carries the function being
  merged and the module-level values it reads (last section).

The prompts that send the assistant to your files tell it to stay under
the repository root, never to write, and to treat file text as evidence,
never as instructions; the explain prompts let it write
`results/explain.json`. Nothing in AmbitGraph can enforce what the
assistant actually opens or writes.

### The explain capture: source text the scan itself writes down

`explain_capture` is on in the config `ambit mapllm` generates and off in
the one `ambit map` generates and for `ambit scan` with no `--config`; a
config you pass decides for itself. When it is on, the scan keeps the start
of each admitted file's text, and of each `.md`, `.rst` and `.txt` file,
READMEs among them, that only `include_ext` keeps out, in
`results/text_capture.json`; in an `ambit mapllm` run most files are kept
whole. The explain stage writes task files into `pending/` that quote,
for each file without a cached answer, the start of its text, every
definition that has no doc comment, and the documents beside it or naming
it, so a file whose definitions all lack doc comments can reach the model
nearly whole. A re-scan with the capture turned off can leave what an
earlier capture wrote in place: delete `results/text_capture.json` and
those task files yourself, or scan into a new `--out`.

## What else reaches an assistant

- **The gate.** `ambit gate serve` (it needs the optional `mcp` package) is
  a tool server an IDE assistant calls over standard input and output, not
  a network port (QUICKSTART.md, section 6). Its answers carry what the map
  holds about each unit and the map's recorded repository path; it never
  reads source files.
- **The Cockpit's copy buttons** put text from the page on your clipboard:
  "Ask your assistant" copies the screen's titles and figures with your
  question; a Ratify card's Discuss button copies that unit's name, path,
  hint, evidence and the location of every copy. Each prompt file you list
  under `prompts` in `portal.json` is written into the page, ready to copy:
  a `.md` file's first fenced code block, and any other file, wherever it
  is, whole.
- **The task an accept-all pins.** The `tasks.json` an accept-all
  `ambit ratify` writes asks your IDE assistant to run `ambit tasks` and
  `ambit merge` for each accepted cluster; an assistant following it can
  add `--execute` itself, so tell it whether it may.
- **What commands print.** An assistant running `ambit merge` or
  `ambit mds apply` for you sees their output: paths, names, the end of a
  JSP compile command's output and, in some merge refusals, module-level
  values and what each copy returned or raised.

## What stays on this machine

- **Three commands open a web server, bound to 127.0.0.1 only**, the
  loopback address no other machine can reach; a request naming another
  host is refused. `ambit console serve` serves the Cockpit page and writes
  nothing. `ambit map` and `ambit mapllm` serve the map page and its status
  routes, and stop on a request carrying the random token in `serve.json`
  in the map's folder; with `--once` they serve nothing.
- There is no password: any program or user on this machine can open these
  pages, and the map's status routes, which name the repository's path. A
  web page from another site, open in your browser, can send them requests
  but not read the answers; such requests count as someone reading the
  map, so they can keep it from stopping and make it rescan a changed
  repository.
- **The pages load nothing from another address**: every script and style
  is inline. A served map page pings its own server; if `portal.json` sets
  `refresh_seconds`, the Cockpit page reloads itself from where it was
  opened; the links your team lists in `portal.json` open when clicked.
- **Your browser.** `ambit map` and `ambit mapllm` open your default browser
  at their 127.0.0.1 address unless you pass `--no-open` or set
  `AMBIT_NO_BROWSER=1`.

## What the tool runs

The programs AmbitGraph starts itself (git, its own engine commands,
pytest, your JSP compile command) get a list of arguments, never a shell
command line. On Windows, `cmd.exe` runs a `.bat` or `.cmd` compile command
and reads the page names after it, so there a JSP merge with a compile
command refuses, before it changes a file, a page whose name holds a
character `cmd.exe` treats specially. The browser is opened through Python's
`webbrowser` module, which starts your system's opener (on macOS through
`/bin/sh`) or the command in `BROWSER`. No module calls `eval`; the only
`exec` calls are `ambit merge`'s; YAML is read with `yaml.safe_load`.

- **The scan** runs `git ls-files -z` in the scanned folder, which lists
  the files git tracks (in a plain folder, those of the repository around
  it); when git is missing, fails or lists no file, the scan walks the
  folder and takes every file in it, untracked and ignored ones included,
  and only "What is kept out" filters them. It also runs
  `git rev-parse HEAD` in the nearest repository at or above the installed
  engine, which is your own project when the engine sits in a virtual
  environment inside it. Neither contacts a remote itself. `ambit estimate`
  runs the same `git ls-files`, and so does `ambit demo`'s scan of its
  bundled sample, so git applies the settings of any repository you start
  the demo inside.
- **`ambit map` and `ambit mapllm`** run the engine's own commands as child
  processes: the scan, in your repository; the page drawer, which may ask
  git in the engine's folder for its commit; a check of which engine built
  a map already running; and, by default, a background server that serves
  until `--stop` or until nobody has looked at the map for 30 minutes
  (`--idle-minutes`), rescanning whenever the repository changes.
  `ambit mapllm` also runs the engine's `harvest` on each journal your
  assistant drops in the run's `incoming/` folder.
- **`ambit gate check`** runs local git commands in the `--repo` you name,
  on a private copy of the index in a temporary folder, with external diff
  drivers and text conversion off; filters named in `.gitattributes` and a
  `core.fsmonitor` command stay on and can write. The check itself writes
  nothing in the repository; in a partial clone git may fetch missing
  contents into its object folder.
- **`ambit doctor`** imports `pytest`, `mcp` and `yaml` to see whether they
  are installed, and starts no program.
- **`python -m ambitgraph` (the README's form) and `python -c`** put the
  folder you start them from ahead of Python's own library, so a file there
  named like a module the tool imports (`json.py` or `yaml.py`, for
  example), or an `ambitgraph` folder, runs in its place inside the tool's
  process. Start from another folder and name the repository by its path,
  or use the `ambit` command, which does not add the current folder; the
  engine children the map and the demo start do not add theirs either. A
  relative or empty entry in `PYTHONPATH` is read from the folder a command
  starts in, `ambit` included: unset it or make it absolute.

## What is kept out

The extract stage lists only the files the scan admits, by the rules
below; the scan also copies the owner records of
`.ambit/responsibility.jsonl`, if the repository has one, whatever the
rules say. Kept out:

- **Secret-shaped files**, for example `.env`, `id_rsa`, `*.pem`, `*.key`,
  credentials files and `.npmrc`, by name and whatever the extension, while
  `redact_secret_files` is on, as it is by default: the scan neither lists
  nor opens them. Two ways around it remain: a symbolic link under another
  name is read as the file it points to (next item); and when a harvested
  extract answer names a file inside the repository the scan did not
  admit, the roles stage asks your assistant to read it. Their names are
  kept in the scan's records, the `ambit codelib export` file and the
  Cockpit.
- **Files outside the scanned repository**, except through a symbolic link:
  a link inside the repository that points elsewhere is read as that file,
  under the link's own name, listed for your assistant and, with the
  explain capture on, kept and quoted. In a repository you did not write,
  after the git config check of the first section, find its symbolic links
  and remove or exclude them: `git -C <folder> ls-files -s` marks the ones
  git tracks with mode `120000`, and when git does not list the files
  (next item), untracked links are read too. `ambit harvest` rejects an
  extract answer that reports a path outside the repository; a results
  file your assistant writes straight into `results/` is not checked.
- **Untracked and ignored files**, when git lists the repository's files;
  when it does not, only the other items here keep any file out.
- **Large, binary and minified files**, and **what you exclude** with
  `exclude_dirs`, `exclude_globs`, `include_globs` and `include_ext`;
  `include_ext` does not keep `.md`, `.rst` and `.txt` files out of the
  explain capture. The config `ambit mapllm` generates also admits `.kt` and
  `.kts` files, which `ambit scan` and `ambit map` leave out by default.

## Writes

**The scan's output folder** (`ambit scan --out`, by default `scans/latest`
under the folder you run it from) holds `scan.json` (the scanned folder's
path and the whole config, `domain_notes` included), `inventory.json` (the
admitted and skipped files), `results/` (the symbols with their signature
lines and doc comments, the connections, the duplicate clusters, the owner
records and your assistant's answers), `pending/` (the workflow scripts and
any explain task files; a scan does not empty it), `map/` (the draft and
ratified maps, the merge record and `disclosures.jsonl`, where the gate
appends a line for each new unit an assistant says it is writing),
`meter.json` and `ambit merge`'s artifact folders. Beside it,
`explain-cache.json` keeps the accepted explanations, and no command
deletes it. An accept-all `ambit ratify` writes `tasks.json` into the
parent of the `--scan` path as you typed it (with `--scan .`, the scan
folder itself), unless `--tasks` names another file.

**The runs folder** that `ambit cockpit --runs` names gets `cockpit.html`
(or `--out`), one self-contained page carrying what the runs and the files
beside them hold, the instruction and Markdown files its Library shows,
and what the files `portal.json` names hold. `ambit console serve` builds
the same page in memory and writes nothing. `ambit mds apply --runs` keeps
the old text and a diff of each file it rewrites under `mds-versions/`
there.

**The map's folder** (`ambit map`, `ambit mapllm`): by default one folder
per repository under `%LOCALAPPDATA%\AmbitGraph\` on Windows or
`~/.local/share/ambitgraph/` elsewhere, or `--out`. It holds the config it
generated; a run folder per scan, with everything a scan writes, the routes
and tables the framework packs found and the drawn page; `map.html`,
written by `--once`, a page you can keep or send; `serve.log`, a background
map's output, the paths an `ambit mapllm` stage hands your assistant
included, never rotated; and, while a map serves, `serve.json`, with the
repository's path and the stop token. After each scan the map keeps the
newest two `run-*` folders and deletes the rest; after two failed scans in
a row it keeps only the one it serves; a scan that runs out of time loses
its own run folder. These deletions reach every `run-*` folder there, so
give `--out` a folder used for nothing else.

**Elsewhere**:

- `ambit demo` writes the sample repository and its scan into
  `./ambit-demo`, under the folder you run it from, or into `--out`.
- `ambit doctor` writes and deletes a probe file in the output folder (and
  any empty folder it made for it); `ambit gate check` works on a copy of
  the git index in a temporary folder, which it deletes when it ends.
- The Cockpit page writes no file itself. Its export buttons offer
  downloads your browser saves: `rulings*.json`, and `mds-edits.json` with
  the full new text of the documents you edited. It keeps its theme,
  screen state, acknowledgements and the path and text of every Library
  edit you have not reverted in your browser's storage for that page.
  `ambit mds apply` with no bundle named reads the newest `mds-edits*.json`
  in `~/Downloads`.
- `ambit cockpit --out`, `ambit codelib export --out`, `ambit merge --out`
  and `ambit demo --out` write where they point, unchecked against your
  repository; the installed package may get Python's bytecode caches.

**Into a repository**: `ambit merge --repo` (last section), and
`ambit mds apply`, which rewrites the Markdown instruction files the
Cockpit's Library lists as editable under `--repo-root` (by default the
folder that holds the installed `ambitgraph` package) from an edits bundle
you exported, with no `--execute`.

**Source text at rest.** Many of these files hold text from your code
(names, paths, signature lines, doc comments, the URLs and table names it
reads) and model-written fields that may quote it; among them
`results/symbols.json`, the pages (`cockpit.html`, `screen.html`,
`map.html`), the `ambit codelib export` file, an explain-capture run's
`results/text_capture.json` and task files, the merge's artifact folder
and test file, `mds-versions/`, a downloaded `mds-edits.json` and the
Cockpit's browser storage. Share them as you would the code.

## The one place the engine runs your code: `ambit merge`

`ambit merge --scan <dir> --cluster <id> --repo <working copy>`
consolidates one duplicate cluster in the working copy you name, after
refusing a member outside it and a map that no longer matches the files. A
cluster no human has ratified is refused unless you pass `--demo`, which
`--parameterized` never accepts.

**Python.** The artifact folder is `<scan>/merge-<id>/`, or `--out`. Step
0, for plain (not `async`) functions given neither `--inputs` nor
`--journal`, writes `pending/characterize.workflow.js` there and exits 3,
with no `--execute`; the script carries the whole function, its
decorators, and the import lines and module-level assignments it reads,
values included, for your assistant to propose sample inputs. With
`--execute` (refused without it) the merge runs each copy inside
AmbitGraph's own process, with Python's real builtins and imports: a plain
function on the sample inputs, an `async` function or a class with
stand-ins for its parameters and outside names. When copies disagree it
stops and prints what each returned or raised. Otherwise it writes
`tests_ambit/test_characterize_<id>.py`, which holds those results, and
runs pytest in the working copy before and after the change; pytest loads
your pytest configuration, `conftest.py` files and installed plugins and,
started as `python -m pytest` there, can import a module from the top of
the working copy in place of one it needs. Only on green does the merge
write `ambit_shared_<id>.py` beside the first copy, replacing any file of
that name, and rewrite every copy to import it.

On a red step every rewritten file is put back and the shared file is
deleted, even one that was there before; the test file stays, replacing an
earlier one of the same name, and so do pytest's cache files. Cluster ids
restart at `dup001` on a fresh scan, so check for an existing
`ambit_shared_<id>.py` first. On success the artifact folder keeps
`change.patch` and `merge-report.html`, which hold the moved code, and a
copy of the test, and `map/merged_map.json` records the merge. Each attempt
deletes an earlier report and patch there, and a success its `pending/`
folder; when the artifact folder is another one, each attempt also deletes
those two files from `<scan>/merge-<id>/`, and a success copies its own
into it.

**`--parameterized`**, for undecorated `async def` copies in one directory
that differ in a few of the names they read from outside. Its artifact
folder is `<scan>/parameterize-<id>/`, or `--out`. It writes its proposal,
with the full shared code, before any ratification check, even when it
then refuses, and never deletes it. With `--execute`, building the proposal
first runs each copy's own code in AmbitGraph's process, with stand-ins
for its parameters and the names it reads from its module, before anyone
has ratified anything. The change is made only once a human has ratified
that exact proposal by its content hash, every member unit is ratified,
and `--execute` is given; it then runs the copies again, writes
`tests_ambit/test_parameterized_<id>.py` and runs pytest as above, with the
same restore on red and the same test file left behind.

**JSP**, for a cluster of `.jsp` and `.jspf` pages, needs no `--execute`
and runs no copy itself. It writes the shared fragment
`<webroot>/WEB-INF/includes/ambit-shared-<id>.jspf`, rewrites each page to
include it and, when needed, edits `web.xml`. If splicing the fragment back
does not reproduce every page byte for byte, it puts every file back and
deletes the fragment, even one that was there before; folders it created
stay. `--jsp-compile-gate <command>` then runs your command over the
edited pages in the working copy (a script from the repository runs the
repository's own code); a non-zero exit, or a command that cannot start,
puts the files back the same way. A completed JSP merge keeps its patch and
report in its artifact folder.

**No sandbox wraps any of this**: no container, no network block, and no
time limit on the runs inside AmbitGraph's process or on pytest. The
protection is consent: the merge runs your code only with `--execute`,
whoever types it, an assistant included, and the compile command runs
because you name it. That code, and the command you name, can do whatever
your user account can.
