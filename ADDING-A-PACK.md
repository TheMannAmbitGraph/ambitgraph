# Adding a pack

A *pack* is how the map learns to read one more framework in one more language. This page
is for anyone who wants to write one.

## What a pack is, and is not

The map already knows a fixed set of things it can say about your code — a route, a mount
between two routers, a reference to a table, and so on. A pack never adds to that set. It
teaches one of those *existing* kinds a new framework's syntax: the Flask pack and the
FastAPI pack both produce the same kind of route fact, from two completely different
decorator styles. Writing a pack for a stack the map does not yet read — Sinatra, say —
means finding Sinatra's own way of writing what the map already knows how to talk about,
never inventing a new thing for the map to say.

This is deliberate. The map's honesty rests on a small, closed vocabulary of claims, each
with its own tested rule for when it is allowed to speak. A pack that could mint a new kind
of claim would also have to invent a new rule for when that claim is true — and nothing
would have tested it. A pack stays inside the vocabulary that already exists.

## The detection contract

Before a pack reads a single line of source, it answers one question: does this repository
look like it uses the pack's framework at all?

That question is answered by `detect(probe)` — a single function, given a `Probe`: the
dependency manifests the scan found in the repository (`package.json`,
`requirements.txt`, `pyproject.toml`), walked to a bounded depth so a monorepo's
subpackages are seen without an unbounded filesystem crawl, plus `has_dirs` — the set of
directory names that same walk saw, for the one exception described below. The rule is
**dependency membership** — is the framework's package name declared in one of those
manifests? — never scanning source files, and never matching a config file that might not
mean what it looks like. Every shipped pack but one is exactly this (`contract` is
`ambit_map/dialects/contract.py`; every shipped pack is a module beside it, such as
`ambit_map/dialects/flask_pack.py`):

```python
def detect(probe):
    return "flask" in contract.probe_py_deps(probe)
```

The one exception, named honestly: the Supabase pack *also* detects a bare `supabase/`
directory — the migrations folder the Supabase CLI itself creates — because that directory
is unambiguous evidence of the framework even when the application code is written in a
language the map has no client-library manifest for at all (a Supabase-backed Go or Rust
service, say, with no `package.json` or `requirements.txt` to hold the dependency name).
`contract.probe_has_dir_named(probe, "supabase")` is that check, and it is the *only*
directory-name match any shipped pack makes. A directory name is weaker evidence than a
manifest entry — a folder can be named anything, for any reason — so this exception holds
for one pack and one directory, and is not offered as a general technique. A
pack proposing a second directory-name check should expect to justify it the same way: name
the directory, name why no manifest can see what it sees, and accept that "detects by
dependency membership" will no longer describe your pack alone — it will need this same
paragraph, honestly extended.

Detection is not a filter for convenience. It is the gate every later claim depends on.
The map records, for every pack it ships, whether that pack detected — true or false,
every scan, every pack. That single boolean is what makes "no framework this map
recognizes was found here" a sentence the map is entitled to say: it did check, and it can
name what it checked. A pack that never runs `extract()` because it did not detect
contributes nothing, and the page says nothing on its behalf. A pack that detects and then
finds nothing is a different, equally honest statement — "checked, found none" is not the
same claim as "never checked."

## extract(): the fact planes

A pack module ends with `PACK = contract.DialectPack(name=..., version=..., detect=detect,
extract=extract)`, and the map runs it only once that `PACK` is added to `all_packs()` in
`ambit_map/dialects/contract.py`.

Once a pack detects, the orchestrator hands `extract(files, model)` the scan's own unit
model and the text of the files inside the subtree that actually earned the detection —
not necessarily every file in the repo. When a repo-wide signal is what triggered
`detect()` (a root-level manifest, or the Supabase directory exception above), `files` is
the whole repo. But when it was one
subpackage's own manifest, alone, that satisfied `detect()` — the common monorepo shape —
`files` is narrowed to that subpackage's own directory, so a library repo's unrelated test
suite or a sibling service that never declared your framework's dependency is never handed
to your pack, even though the scan read it. The orchestrator does this by calling your
`detect()` again, once per manifest it found, each time against a `Probe` carrying only
that one manifest in isolation — so a pack author writes no extra scoping code; the same
`detect()` you already wrote decides both "does this repo qualify at all" and "which part
of it does". If a route you know exists in your fixture is missing from your pack's
output, check first whether its file lives outside the directory that declared your
dependency. The pack returns a `DialectFacts` — a small, fixed set of fact planes, each of
which feeds one of the map's existing kinds:

- **routes** — `Route(method, path, uid, line, via)`. One HTTP-visible entry point: a
  decorator, a call, whatever your framework's own way of declaring "this function handles
  this path" looks like.
- **mounts** — `Mount(prefix, router_name, uid, line, ...)`. One place a repo wires a
  sub-router into the app, at a literal prefix or the application root. A mount is written
  to the run's `product-dialect.json` with the pack's other facts, as the mounts of the
  Flask and FastAPI packs are; the map page does not draw it.
- **table_refs** — `TableRef(table, op, uid, line, api)`. One place your framework's own
  client API names a table by string — `supabase.from("orders").insert(...)`, not a raw
  SQL scan. (The map already has a separate, language-blind reader for SQL text; a pack's
  `table_refs` is for API-shaped access, where the table name is a plain argument to a
  call.)

Every field on every one of these is read, never inferred. If a path is built by string
concatenation, if a methods list comes from a variable, if a mount's prefix is anything but
a literal string — the pack does not guess. It also does not simply drop the site. It
records an `UnknownSite(uid, line, why, path="")`: this line exists, here is what it looks
like, and here is why the pack could not read it as a fact. These records are kept in the
run's `product-dialect.json`, never dropped in silence.

Alongside routes and mounts, a pack carries its own short `blind` tuple — plain sentences
describing the specific things its own extraction does not attempt, even where the syntax
is well-formed. The Flask pack, for instance, says outright that it does not compose a
blueprint's prefix across nested mounts, and that routes registered through
`add_url_rule()` rather than the `@app.route` decorator are not read. Whenever the pack
detects, these sentences are written to the run's `product-dialect.json` beside its
`UnknownSite` records. The map page shows neither, so that file is where someone using the
framework in one of those ways finds why a route they know exists is missing.

Quarantine over guess, a disclosure sentence for every known gap, and a record of every
site a pack could see but could not read — that is the whole honesty contract a pack signs.

## The test every pack owes

Prove a pack with fixture source files, written in the framework's real syntax, and a test
that runs the pack through its real entry points, `detect()` and `extract()` — never a
hand-built fact object asserted against itself. A test that
constructs a `DialectFacts` by hand and then checks that the same object equals itself
proves nothing about whether the pack's regex, or its detection, actually works on real
source text.

Build that proof in four parts:

1. A small fixture file, written in the target framework's real syntax, covering the
   ordinary case and at least one case your pack must refuse (an f-string path, a computed
   prefix — whatever your own `UnknownSite` sites are).
2. A call through the pack's own `detect()` against a `Probe` built the same way the
   orchestrator builds one, proving the framework is recognized from its manifest and
   nothing else.
3. A call through `extract()` against the fixture text and a model that actually carries
   the fixture's own unit ids — proving a fact only ever attaches to a uid the scan really
   saw.
4. An assertion on the resulting facts *and* on the `unknown_sites` your refusal cases must
   produce — a pack that never tests its own refusals has not tested its honesty.

## The bounded cost

Every pack shipped with this project so far follows the same shape: a `detect()` of a few
lines and an `extract()` built from the shared regex/text helpers in `contract.py` (balanced-
paren argument scanning, literal-string extraction, comment/string blanking — none of it
framework-specific, all of it reused). The smallest of
the five, at 165 lines including its own comments, covers a framework with no mount
concept at all; the largest, which also reads two fact planes none of the others need, is
437. A new pack for a stack of ordinary shape sits somewhere in that range — a few hundred
lines, not a few thousand — and no part of it touches the filesystem, a network socket, or
a language model.

## What a pack does not do

- **No network.** A pack is a pure function of the text it is handed. It never makes a
  request.
- **No model.** Extraction is regex and balanced-text scanning over source the scan
  already read — never an LLM call, never a probabilistic guess dressed as a fact.
- **No guessing.** Anything a pack cannot read as a literal is an `UnknownSite`, not an
  invented value.
- **No new kinds.** A pack teaches an existing kind of claim — route, mount, table
  reference — a new framework's syntax. It never adds a new kind of claim to the map's
  vocabulary.
