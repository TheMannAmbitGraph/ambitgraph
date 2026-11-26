# The mapllm ingestion contract — the shapes your assistant's files must carry

ambit-map-enrich.md already states the law this document generalises: "Today's supported path
is Claude Code; any capable assistant can satisfy the same contract, because your artifacts are
plain JSON on your disk." That clause is the whole idea — this document turns it into an actual
schema, so an assistant that is not Claude Code (or a hand-written script) can write a
conforming file directly and be read exactly the same way.

The law stated plainly, again, because it never changes: everything in this document produces
*judgment*, not measurement. Of these files, only the `explain` stage's lines appear on the map —
each under its own EXPLAINED mark, never counted as the code's own words (see that stage below);
the other stages build the draft map, which the Cockpit, `ambit ratify` and the gate read. A
plane built from this contract DECORATES the map; it never becomes authoritative over anything
the scan itself measured.

## Two ways to produce these files

1. **The workflow-script loop** (ambit-map-enrich.md's own loop): run the script `pending/
   <stage>.workflow.js` in your assistant session, then reduce its journal with `ambit harvest
   <stage> --scan <run-dir> --journal <journal>`. The harvester folds one or many analysts'
   records into the single `results/<stage>.json` file this document specifies below —
   deduplicating, validating against the enumerations each stage declares, and degrading a
   partial or malformed record rather than discarding the run's other work.
2. **The direct-results door**: write `results/<stage>.json` yourself, in the exact shape this
   document names for that stage, and skip the workflow-script loop entirely. mapllm's conductor
   accepts a directly-written results file exactly as it accepts one `ambit harvest` produced —
   the file on disk is the whole contract; nothing tracks how it got there.

Either way, a stage advances only once its `results/<stage>.json` exists; re-running the same
scan command against the same output directory picks up from there.

## The stage results files

Every stage below is optional except `extract`, `cluster`, and `roles` — `explain` runs only when
the scan config turns `explain_capture` on, as `ambit mapllm` does; `vocab` runs only when the
scan config declares a vocabulary or `ambit scan --vocab` names a vocabulary file; `ownership`
runs only when the scan config declares ownership areas; `suggest` runs only when the draft has
ambiguous units queued for a human's ruling.

### The `explain` stage — `results/<stage>.json`

Runs only when the scan config turns `explain_capture` on — `ambit mapllm` does, with wider
excerpt bounds (`capture_bounds`, recorded in the run's `scan.json`); a plain `ambit map` or
`ambit scan` leaves it off and never pauses here. When it runs it is the FIRST paid stage,
straight after the free deterministic plane and before `extract`, and the cost band prints there.

It writes, under the run's `pending/` folder, one instruction file named `explain.task.md`, one
file per batch of units beside it (`explain.batch-*.md`), and the workflow script
`pending/<stage>.workflow.js`. A file whose current bytes already hold a cached answer is never put
in a task again; when every file's do, the stage is skipped and costs nothing.

Each batch's agent returns one answer per file:

```json
{"answers": [
  {"uid": "helpers.py", "sha1": "a1b2c3d4e5f6",
   "purpose": "why the file exists", "does": "what it does when it runs",
   "must_not": "what it must never be used for", "card": "one line a reader can scan",
   "names": ["shout"],
   "definitions": [{"key": "shout@3", "line": "Turns a message into its loudest form."}]}
]}
```

`definitions` is a list — never a map — so two lines for one key stay visible and are both
refused. Its keys are `name@line`, exactly as the batch file gives them. The results file
`ambit harvest explain` writes, and the one the direct-results door writes, has this shape:

```json
{
  "v": 2,
  "explanations": {"helpers.py": {"uid": "helpers.py", "sha1": "a1b2c3d4e5f6",
                                  "purpose": "…", "does": "…", "must_not": "…",
                                  "card": "…", "names": ["shout"]}},
  "missing": [],
  "invalid": [],
  "definitions": {
    "explained": {"helpers.py": {"sha1": "a1b2c3d4e5f6",
                                 "lines": {"shout@3": "Turns a message into its loudest form."}}},
    "invalid": [],
    "missing": []
  }
}
```

A card and every definition line are shown on the map, so each is refused whole — never edited —
unless it is one sentence on one line of at most 120 characters with no digit, no number word, no
code-shaped word (an underscore, a bracket, a slash, a colon, a dotted or camel-cased name, a word
opening with a hyphen or holding two), no capital after the first word, no acronym, and none of
the names the file defines or reaches. A refused line goes to `invalid` with its reason and is
never shown; a line for a key nobody asked is refused as `unknown-key`.

Unlike every other stage here, these lines appear on the map: the map shows a definition's line
in that definition's own entry, and a file's card as its brief, each under an EXPLAINED mark
naming the producer recorded for that file. A line is never counted as the code's own words and
never shown where the code carries its own.

**The map never shows this stage's results file as it stands.** Every scan re-checks every line
the run holds — its own results file, by either door, and the accepted answers kept in
`explain-cache.json` beside the run directories, which run rotation never deletes — against the
current rules and the current graph, and writes the result to the run's carried file,
`explain.carried.json` in its `results` folder. That checked file is the only one the map reads,
and it names each file's own producer under `producers`. A line written against bytes that have since changed is refused as `stale-sha1` until
the file is answered again.

### The `extract` stage — `results/<stage>.json`

```json
{
  "units": [
    {
      "anchor": "helpers.py::shout",
      "file": "helpers.py",
      "hook": "shout",
      "granularity": "component",
      "role0": "structure_owner",
      "hint": "a small formatting helper",
      "ev": "imported and called by main.py",
      "similar_to": []
    }
  ],
  "uncovered": []
}
```

`granularity` is one of `module` (whole-file scope), `component` (a cohesive unit inside a
file), or `fragment` (a small piece that composes into larger units) — or the empty string when
unknown. `role0` is one of `structure_owner` (this code DEFINES the shared structure), `filler`
(this code USES a structure defined elsewhere), or `unclear`. `anchor` is `file::hook` — the
stable pair every other stage's file joins on. `uncovered` names manifest paths no unit was
reported for; it is informational, never a refusal.

### The `cluster` stage — `results/<stage>.json`

```json
{
  "families": [
    {"name": "widgets", "members": ["helpers.py::shout", "main.py::run_report"]}
  ]
}
```

Every anchor from `extract.json` appears in exactly one family's `members`. A unit that fits no
real family belongs in one named `singletons`, never omitted. An optional `warnings` array
(strings) may accompany a run that had to degrade rather than discard part of the reduction.

### The `roles` stage — `results/<stage>.json`

```json
{
  "roles": {
    "helpers.py::shout": {"role": "structure_owner", "parent": "", "confidence": "high",
                              "family": "widgets"},
    "main.py::run_report": {"role": "filler", "parent": "helpers.py::shout",
                                "confidence": "high", "family": "widgets"}
  }
}
```

Keyed by anchor. `role` is `structure_owner` | `filler` | `unclear`. `parent` is the anchor a
`filler` delegates to, written verbatim as anchor text (empty when there is none). `confidence`
is `high` | `medium` | `low`.

### The `vocab` and `ownership` stages — `results/<stage>.json`

`vocab.json` is written only when the scan config declares `vocabulary` or `ambit scan --vocab`
names a vocabulary file; `ownership.json` only when the scan config declares `areas`. Each of
these declares a mapping of names to definitions.

```json
{
  "assignments": {
    "helpers.py::shout": {"family": "widget", "confidence": "high"}
  },
  "missing": [],
  "invalid": []
}
```

`vocab.json` uses the key `family`; `ownership.json` uses `area` in its place. The value is one
of the config's own declared names, or `"none"` (vocab) / `"unknown"` (ownership) — any other
value is rejected into `invalid`, never silently accepted. `missing` names anchors this file
assigns nothing to.

### The `suggest` stage — `results/<stage>.json`

```json
{
  "suggestions": {
    "helpers.py::shout": {"ruling": "keep", "rationale": "a tiny standalone helper, used once."}
  },
  "missing": [],
  "invalid": []
}
```

`ruling` is `keep` or `wrong` only — never `defer`; deciding later is the human reviewer's own
authority, not a machine suggestion. A missing or empty `rationale` is rejected into `invalid`.

## The draft's own version and producer record

Once every required stage's results file exists, the scan assembles `map/draft_map.json` — the
one artifact this whole contract exists to make honest. It carries two fields that record its
version and its producer:

```json
{
  "v": 1,
  "producer": {
    "recorded_at": "2026-08-30T00:00:00Z",
    "config_hash": "sha1:0123456789ab",
    "engine_fingerprint": "…64 hex chars…"
  }
}
```

`v` is the draft's schema version. `producer.tool`, when present, names in plain free text what produced the
stage results this draft was assembled from. Nothing in this contract names a producer for you:
a `results/<stage>.json` header carries no `producer.tool` unless something put one there — the
workflow-script loop does not name itself automatically. Today that something is `ambit harvest`'s
own `--producer` flag:

    ambit harvest <stage> --scan "<run-dir>" --journal <journal> --producer "your assistant's name and version"

`--producer` is optional and free text — name any assistant or tool, or omit it entirely. A
direct-results-door author writing `results/<stage>.json` by hand carries the identical header
shape without touching this flag at all: `{"producer": {"tool": "..."}}` sitting on the results
file is all either path needs to produce. When the `extract` stage's own `results/<stage>.json`
header never named a producer (the flag was omitted, or a legacy file predates this contract),
`producer.tool` is **omitted entirely** from the draft, exactly as the example above shows — never
written as a placeholder string, never guessed. A key that is present is always a real name
someone gave; a key that is absent means no one gave one. Whitespace-only names (`"   "`) count as
no name at all, on both the writing and the reading side, and are stripped before anything is
stored — `ambit harvest --producer " "` prints one plain line saying so rather than silently
writing a blank name. `producer.config_hash` is the scan's own configuration hash (the same
value `results/symbols.json` and `results/edges.json` already carry); it names the scan
configuration the draft was produced against. `producer.engine_fingerprint` mirrors the draft's
own top-level fingerprint field, absence-disclosed the identical way (an
`engine_fingerprint_absent` flag stands in when no fingerprint could be computed).

## Six ways a conforming file can still mislead

The rules above are the shapes; beyond them there are
six ways a conforming file — or the run that produces it — can still mislead a reader even
while it parses cleanly. Each is a rule for the assistant
writing these files directly, not a change to the shapes themselves.

- **`parent` is a verbatim anchor, or the empty string — never prose, and never an external
  framework's name.** It is the exact `file::hook` text some other unit's own `anchor` field
  carries, copied byte for byte, so a reader can follow it with a lookup, not a guess. It is
  never a sentence describing the relationship ("extends the base template"), and never the name
  of a class, component or framework this scan's own unit set does not contain: when a filler's
  true parent lives OUTSIDE what this run analysed — a third-party base class, a library
  component — the correct value is the empty string, the SAME value written when there is no
  parent at all. The external case IS the empty-string case; it is never spelled out in its own
  words instead.
- **Evidence carries conclusions, never scratch reasoning or self-corrections.** The `ev` field,
  and every free-text evidence field this contract accepts, states what you found — never the
  thinking that got you there, and never a correction written into the record after the fact
  ("actually, on reflection, it might instead..."). A reader who has to debug a train of thought
  to recover the actual claim was handed reasoning, not evidence.
- **Counts never go inside an anchor.** An anchor names WHICH unit a record is about — it is an
  identity, never a place to carry a measurement. A number belongs in a field built to hold one,
  or is left out; folding it into the anchor text itself (`"helpers.py::shout (12 calls)"`) turns
  an identity into a claim, and the two must never be the same string.
- **Never write "not in this file set," or any other claim about the file list's horizon.** A
  large repository is read in chunks, and each analyst sees only the subset it was handed — a
  sentence asserting what is or is not present ANYWHERE in the repository is a claim about ground
  this one pass never covered. Worse, the harvester's own reduction keeps every evidence sentence
  it receives VERBATIM: a horizon claim that was true of one chunk's own narrow view is carried
  unchanged into the assembled draft, where it now reads as a claim about the WHOLE repository —
  and is simply false there. State only what this pass itself observed inside the files it was
  actually given.
- **The number of stages a run produces is repository-dependent — never a fixed count to
  expect.** `explain` runs only when the scan's own config turns its capture on; `vocab` runs
  only when the config declares a vocabulary or `ambit scan --vocab` names one, and `ownership`
  only when the config declares areas (see "The stage results files" above);
  `suggest` runs only when at least one unit could not be accepted in bulk (the next rule
  names every reason that can queue one). Watch until the conductor's own exit; never assume
  in advance how many stages a given run will produce.
- **The `suggest` queue is every unit the draft could not accept in bulk, and each entry's own
  `why` field names every reason that queued it, comma-joined, in the engine's own words.** Four
  independent checks fill the queue: `role == "unclear"` writes `"role unclear"`; otherwise a low
  `confidence` writes `"low role confidence"`; no structural family assigned by the `cluster`
  stage writes `"no structural family"`; low vocabulary confidence from the `vocab` stage writes
  `"low vocabulary confidence"` — a unit can carry more than one of these at once, and none of
  them is about duplicate code. Rule on the entry's OWN stated `why`, never a guess at what queued
  it: for `"role unclear"`/`"low role confidence"` the question is "was my own prior uncertainty
  justified" — but the other two reasons ask a genuinely different question, and the `why` string
  is what tells you which one you are actually answering. Read it before ruling; do not assume it
  is always the hedging question.
