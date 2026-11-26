"""The AmbitGraph product package — the shipped two-tab map (Graph + Library).

Consumes the engine's artifact files (results/symbols.json, results/edges.json)
and drives the engine only as a subprocess (ambit scan). Imports NO engine
code — not ambitgraph — and the wall is mechanical:
tests/test_import_boundaries.py. The engine reaches this package
only through a sanctioned lazy seam in ambitgraph/cli.py (`ambit map`)."""
