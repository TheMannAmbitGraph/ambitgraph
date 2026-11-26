# Prose judgment — the optional assistant pass

AmbitGraph's map is complete without any AI. Its symbols and edges come from the engine's
deterministic scan of your files, with no model and no network. A line marked EXPLAINED is
different: an explain stage wrote it through your assistant's model, which was given your
code to read.

What a scan cannot tell you is what a unit is **for** — the sentence a human would write.
That is *judgment*, not measurement, and this product never invents it. If you want it, you
run it yourself, with your own assistant. That assistant reads the files the scripts point
it at and sends them to its model provider; DATA-FLOW.md in the project repository lists
what each stage hands over.

## What you need

- A map's run folder, written `<run-dir>` below: the newest `run-*` folder in the map's
  folder. The map's folder is the `--out` you gave `ambit map` or, by default, the folder
  named after your repository under `%LOCALAPPDATA%\AmbitGraph\` on Windows and
  `~/.local/share/ambitgraph/` elsewhere. It also holds the scan config the map wrote,
  `ambitgraph-map.config.json`.
- An assistant that can run a workflow script. Today's supported path is Claude Code; any
  capable assistant can satisfy the same contract, because your artifacts are plain JSON on
  your disk.

A serving map rescans into a new run folder when your code changes, and keeps only its two
newest run folders, so leave the code alone until the loop is done.

## The loop

One harvest advances one stage; the scan names the next stage each time.

1. Advance the run, from your terminal:

       ambit scan <folder> --out "<run-dir>" --config "<map folder>/ambitgraph-map.config.json"

   `<folder>` is the repository you mapped; pass `ambit map`'s own `--config` instead if you
   gave it one. The scan prints `stage '<stage>' is awaiting LLM results.` with the script to
   run, or `scan complete:` once every stage has run. Quote the paths — an unquoted path
   containing a space splits into two arguments.
2. Run that script in an assistant session. The scripts of earlier stages stay in
   `<run-dir>/pending/`; run only the one the scan names.
3. Harvest what it wrote:

       ambit harvest <stage> --scan "<run-dir>" --journal <transcriptDir>/journal.jsonl

   `<transcriptDir>/journal.jsonl` is the journal your assistant session wrote; it is not a
   path this map can know ahead of time.
4. Repeat from step 1 until the scan prints `scan complete:`.

## What you get

The answers build a draft map, `draft_map.json` under the run folder: per unit, what it is, a
role with a confidence, a parent and a structural family name, all your assistant's judgment,
not a measurement. The map page does not show it; the Cockpit and the gate read it. To rule on
it, build the Cockpit with `ambit cockpit --runs "<map folder>"` and open the page it writes,
download the rulings file from its Audits → Ratify screen, and record it with
`ambit ratify --scan "<run-dir>" --rulings "<file>"`.
