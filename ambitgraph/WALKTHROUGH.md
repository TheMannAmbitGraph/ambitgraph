# WALKTHROUGH — the 5-minute "show me", per screen

A five-minute tour of the demo, screen by screen. `ambit demo` runs on one
machine, offline: no API key, nothing spent, no network connection.

**Before you start — one minute, once.** `ambit` is a console script that pip
creates, so install the package first, from a checkout of this repo:

```
pip install -e .
ambit demo --out demo-run
```

Without that install a bare `ambit demo` is "command not found"; the same
run works straight from the checkout as `python -m ambitgraph.cli demo --out
demo-run`. `--out` is only the work directory the demo writes into (default
`./ambit-demo`) — `ambit demo --help` lists it.

The command generates a sample repo, drives the real pipeline over it, and
prints three things: the path to a **Cockpit page** (open it in a browser),
the **duplicate clusters** it found with their MEASURED similarity, and the
**gate's verdict**. Beats 1–5 below are things you POINT AT on that page.
Beats 6 and 7 are commands you run — each has one anchor on the page
and its real command in the terminal; neither is a button on the page.

The sample is "ledgerette", a tiny billing service. Its four LLM stages are
filled by pre-baked synthetic journals so the page renders in seconds — the
page is stamped SYNTHETIC DEMO DATA so nobody mistakes it for a live scan.
The inventory, the fingerprinting, the clustering, the drift numbers and the
gate are the real deterministic engine, computed on this run.

---

**0. In one line (15s).** "AmbitGraph reads a codebase, read-only, and
answers three questions a growing team stops being able to answer by hand:
who owns what, what's duplicated, and what's safe to consolidate — and it
never touches your code without your say-so."

**1. Overview (45s).** Land here. Three blocks, name all three.

The run card is the map of the repo's reusable building blocks. On this run:
6 units, 1 `structural families`, `in duplicate clusters` 66.7% — labelled
MODELED, because it is a formula (duplicate sites ÷ fingerprinted units), not
a reading — 2 duplicate clusters, 6 `units need your ruling`, and a
`gate — what it can answer` chip reading CONTESTED. "The duplication % is
the one formula on this card and is labelled MODELED; every count is read
from the run's artifacts. Where the page labels a figure, the label says how
it was made: MEASURED, MODELED, ASSUMED or JUDGED. We never dress a guess as
a fact."

Below it, where the package runs from a checkout, `Changes that bind you`:
the instruction files at the checkout's root that someone else controls —
README.md, and AGENTS.md where there is one — each with the version you are
looking at and an Acknowledge button. An installed copy has no such file
beside it and does not draw this panel. "A manager may always decide for you.
Never silently: you see who decided it, and acknowledging it is recorded
in this browser the moment you click." Then `IDE session events`: the
Cockpit shows the latest events in an `events.jsonl` beside the runs, a
file your own tools write. Empty on a fresh demo — an honest empty state,
not a blank.

On Overview, Scans and Library, every dotted word taps into the
`What these words mean` fold at the bottom of that screen — open it rather
than improvise. Ratify has its own vocabulary fold instead (beat 3, below);
its dotted words tap back into that one.

**2. Audits → Scans (45s).** The audit surface: the run inventory, and the
map as an audit. Two findings, both open. Take dup001: "2 copies across 1
area", `(= copies × areas, MODELED)` beside a severity of 2 — "that is
leverage, not a danger grade" — and the evidence line naming both sites,
`src/reports/monthly.py:8` and `src/reports/weekly.py:8`. "Two real places,
not the same code described twice. That distinction is the difference between
a finding and noise, and we draw it — same-site descriptions are counted and
named, never counted as duplication."

Under each finding, `the 4-step safety plan` sits collapsed. Open it here;
you will refer back to it in beat 6.

Audits has three destinations in its sub-nav: Scans, Ratify and Code library.
The one you are on is the highlighted tile — clicking it again does nothing,
by design.

**3. Audits → Ratify (60s).** "Nothing the machine says is authoritative
until a human rules on it. The machine advises; the person decides."

The `What you are looking at — start here (2 minutes)` fold sits open by
default — read it FIRST, nothing to click. It defines the vocabulary this
screen uses (unit, family, structure owner vs filler, leverage, JUDGED,
duplicate cluster, what ruling does) and every dotted word on this screen
taps back into it. Skipping it is how a reader gets lost 20 seconds in.

The drift report is where the similarity numbers live — dup001 at similarity
1.0, drift 0.0 (the copy-pasted pair); dup002 at similarity 0.7143, drift
0.1429. "dup001 is the duplicate the sample plants on purpose. dup002 the
scanner found on its own: two window helpers that differ by a constant. Both
are real; both are yours to rule."

The bulk button reads `Compose the accept-all rulings file`, and its own note
says exactly what it does: it fills every open item in the run — including
rows this screen did not draw — with the accepting value, your explicit picks
untouched, and **downloads** `rulings-ledgerette-accept-all.json`. Nothing is
ruled and nothing is cleared until you ingest that file yourself with
`ambit ratify --scan <scan-dir> --rulings <downloads>/rulings-ledgerette-accept-all.json`.
"The page composes; the human executes. It is a compose verb on
purpose — an action verb reads as something that has already
happened." The language rule is the same everywhere: never "delete", always
consolidate, with proof.

**4. Finances (40s).** Cost honesty — including when there is nothing to
show. This run reads `no budget set` and `not metered`: no key was used, so
no tokens were recorded, and the one dollar line is a zero
(`marginal outlay on plan: ~$0 · modeled API value: $0.00`). "That empty
state is the product. We would rather show you a labelled gap than a number
we cannot source."

On a real scan this screen fills from the meter: token counts MEASURED by the
engine, dollars MODELED as tokens × a dated public price sheet, never
presented as a bill. Two things you say here, not click: `ambit estimate
<your-repo>` prints a price band from your repo's own file census before a
single stage runs; and a re-scan is priced per family JOB rather than per
byte, off two MEASURED endpoints — across real runs tokens-per-byte swings 7×
while tokens-per-family-job stays inside 1.8×, so byte-pricing under-quoted
small deltas. The band is MODELED; its endpoints are MEASURED.

**5. Library (20s).** "The reference shelf — the instruction files that travel
with a scan, each with its owner and who may edit it. Readable here, and
where allowed editable: edits stay in your browser and export as one bundle a
human applies. The page itself writes nothing." The shelf fills where the
package runs from a checkout, with the instruction files at the checkout's
root; an installed copy has none beside it, and its shelf reads
`no instruction assets found next to the runs or the engine`.

**6. The payoff — a safe merge (60s).** On-page anchor: `the 4-step safety
plan` you opened in beat 2. That fold is a description, not a button — the
merge is a command a human runs, `ambit merge --scan <scan-dir> --cluster
dup001 --repo <working-copy> --demo --execute`. On this cluster it first
pauses at step 0 and writes a workflow script carrying the function; your
own assistant session runs it, sending the function to its model provider
to propose sample inputs. The copies run when you re-run the command adding
`--journal <transcriptDir>/journal.jsonl` (QUICKSTART.md, section 5, in the
project repository).

"When you ratify a duplicate, the executor consolidates it in four steps: pin
today's behavior with characterization tests that must pass on your CURRENT
code, consolidate into one shared unit, prove the SAME tests still pass, then
hand you a reviewable patch and a report. It never proceeds red, it restores
on any failure, and it runs the copies' code only behind an explicit
`--execute`."

**What it can read — BUILT and MEASURED.** "It reads top-level sync
functions, `async def` coroutines, whole classes, class methods,
and copies that differ by nothing but a systematic rename." The proof is a
census over a real open-source Python corpus (Home Assistant): 71 duplicate
clusters examined, and all 71 duplicate clusters were REFUSED — each with a
true, specific reason. 54 have drifted apart beyond their names, 7 are
identical but for a systematic rename, 4 are written in syntax this Python
cannot parse, 3 are anchored ambiguously, 2 are not a top-level unit, and 1
reads a constant its four sites each bind differently.

**That last one is the strongest case.** Cluster dup004:
four copies of a three-line `async def`, byte-identical, similarity 1.0 — the
merge any duplication tool on the market would take. AmbitGraph REFUSED it,
because each of the four sites closes over its own hidden module constant.
Identical text, four different behaviors. "A tool that merges that pair ships
you a silent production bug. Refusing it *is* the product."

**What actually merges, and at which rung.** For each shape — sync function,
`async def`, whole class, class method — the four-step sequence reaching
green is proven on a FIXTURE built to that shape. The corpus above holds no
real example that qualifies: a green fixture proves the sequence, not that
such a case occurs in that corpus.

**7. The gate (40s, optional).** On-page anchor: the CONTESTED chip on
the Overview run card. This is BUILT and local: one machine, one stdio
server, nothing hosted.

"The gate is the layer your AI assistants ask
BEFORE they generate code. The demo asked it 'build the weekly summary
report' and it answered CONTESTED — the map is still a draft, so it refuses
to green-light what no human has confirmed. Ratify the map and the same
question answers REUSE: here is the unit, call it, don't rewrite it. The CI
half fails any change that quietly re-creates something the map already has;
disclose the re-creation and it passes, with the claim printed for your
reviewers. One command plugs it into Claude Code, Cursor or Copilot —
`ambit gate serve --scan <dir>` — and it is deterministic: no model inside
it and no network port. Its answers, drawn from the map, go to the
assistant you plug it into, which passes them to its own model provider."
The server needs the optional `mcp` package, which the base install leaves
out: `pip install "mcp>=1.2,<2"` adds it.

**Close (15s).** "Read-only by default. Human-ratified. Cost-honest. And it
runs on your machine — point it at your own repo and the first thing it does
is meter *your* code."

Total: ~5 minutes at the timings above, plus beat 7. To try it on your own
repository: `ambit doctor`, then `ambit estimate
<your-repo>`, then `ambit scan <your-repo>`. Its paid stages pause for your
own assistant session, which reads the files the scan admitted and sends
them to its model provider; DATA-FLOW.md, in the project repository, lists
what each stage hands over.
