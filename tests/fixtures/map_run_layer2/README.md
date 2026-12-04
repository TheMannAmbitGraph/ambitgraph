# The Layer-2 golden fixture — produced by a real run, not hand-built

This run dir was produced by running the complete Layer-2 path
over tests/fixtures/map_repo: `ambit scan`
(exit 3, deterministic plane written), then the emitted
pending/extract.workflow.js run in a real Claude Code Workflow session,
`ambit harvest extract`, rescan, the same loop for cluster and roles,
leaving map/draft_map.json with 9 judged units in
4 families. The suggest stage is deliberately left pending — that is Layer
2's normal resting state. pending/ scripts are excluded (absolute paths).
The "repo" value in scan.json and map/draft_map.json is a placeholder
path; nothing else in this directory is hand-built, and mutations for
damaged-draft tests are made in-test from these real bytes.
