"""Probe hygiene — the engine's own test/probe artifacts must never become
map units. Planted probe markers (delta_probe_helper_*,
DELTA_SCAN_MARKER_*) that reach a real scan would enter its queue,
clusters and families — and a safe-merge could then run on the junk
cluster, on real metered tokens. The markers are FRAGMENTS appended
inside legitimate files, so path-level excludes are structurally blind to the
class; the guard lives where every extracted unit passes on every scan path:
harvest_extract(). A probe-shaped FILE is additionally excluded at inventory
time (defense in depth). Reserved namespace: ambit_probe_*.
"""
from ambitgraph.config import ScanConfig
from ambitgraph.duplication import build_duplication
from ambitgraph.harvest import harvest_extract
from ambitgraph.inventory import build_inventory


def rec(units, files_read=None):
    return [{"label": "E0", "value": {"files_read": files_read or [],
                                      "units": units}}]


def probe_unit(file, hook):
    return {"file": file, "anchor": hook, "granularity": "fragment",
            "reuse_role": "unclear", "name_hint": "injected-scan-marker",
            "evidence": "e"}


REAL = {"file": "pkg/sensor.py", "anchor": "async_start_platform",
        "granularity": "component", "reuse_role": "filler",
        "name_hint": "sensor setup", "evidence": "e"}

MANIFEST = ["pkg/sensor.py", "pkg/switch.py"]


def test_probe_namespace_units_rejected_at_harvest():
    out = harvest_extract(
        rec([REAL, probe_unit("pkg/switch.py", "ambit_probe_marker_0")]),
        MANIFEST)
    hooks = [u["hook"] for u in out["units"]]
    assert "ambit_probe_marker_0" not in hooks
    assert "async_start_platform" in hooks


def test_legacy_leaked_probe_names_rejected():
    # ten literal anchors of the delta_probe_helper_ and DELTA_SCAN_MARKER_
    # forms, pinned by name as a golden guard beside the ambit_probe_
    # namespace convention
    leaked = [f"delta_probe_helper_{i}" for i in range(6)] + \
             [f"DELTA_SCAN_MARKER_{i}" for i in range(6, 10)]
    out = harvest_extract(
        rec([REAL] + [probe_unit("pkg/switch.py", h) for h in leaked]),
        MANIFEST)
    hooks = [u["hook"] for u in out["units"]]
    assert hooks == ["async_start_platform"]
    rejected_anchors = {r["anchor"] for r in out["rejected"]}
    assert rejected_anchors == set(leaked)


def test_probe_shaped_file_units_rejected():
    # a normal-looking hook living in a probe-namespace FILE is still a probe unit
    out = harvest_extract(
        rec([REAL, {"file": "pkg/ambit_probe_shared_x.py",
                    "anchor": "helper", "granularity": "component",
                    "reuse_role": "filler", "name_hint": "h",
                    "evidence": "e"}]),
        MANIFEST + ["pkg/ambit_probe_shared_x.py"])
    assert [u["hook"] for u in out["units"]] == ["async_start_platform"]


def test_probe_rejection_is_loud_not_silent():
    out = harvest_extract(
        rec([probe_unit("pkg/switch.py", "ambit_probe_marker_0")]), MANIFEST)
    assert out["rejected"], "a dropped probe unit must be reported"
    assert all(r.get("reason") == "probe-namespace" for r in out["rejected"])


def test_probe_units_never_reach_clustering(tmp_path):
    # end to end through the deterministic stage: a contaminated tree scans
    # clean — probe fragments never appear in clusters OR the honesty buckets
    root = tmp_path / "repo"
    (root / "pkg").mkdir(parents=True)
    (root / "pkg" / "sensor.py").write_text(
        "def async_start_platform(core):\n    return core.add()\n\n"
        "def delta_probe_helper_0(value):\n    return round(value, 2)\n",
        encoding="utf-8")
    (root / "pkg" / "switch.py").write_text(
        "DELTA_SCAN_MARKER_6 = 'w24-mutation'\n", encoding="utf-8")
    harvested = harvest_extract(
        rec([{"file": "pkg/sensor.py", "anchor": "async_start_platform",
              "granularity": "component", "reuse_role": "filler",
              "name_hint": "h", "evidence": "e"},
             probe_unit("pkg/sensor.py", "delta_probe_helper_0"),
             probe_unit("pkg/switch.py", "DELTA_SCAN_MARKER_6")]),
        ["pkg/sensor.py", "pkg/switch.py"])
    assert not [u for u in harvested["units"]
                if "probe" in u["anchor"].lower() or "MARKER" in u["anchor"]]
    dup = build_duplication(root, harvested["units"], ScanConfig())
    everywhere = ([m["anchor"] for c in dup["clusters"] for m in c["members"]]
                  + dup["unanchored"] + dup["too_short"] + dup["same_site"])
    assert not [a for a in everywhere if "probe" in a.lower()
                or "MARKER" in a]


def test_probe_names_with_zero_width_padding_still_rejected():
    # strip() leaves zero-width chars, so a padded
    # probe name would pass a literal-prefix match
    for pad in map(chr, (0x200B, 0x200C, 0x200D, 0x2060, 0xFEFF)):
        out = harvest_extract(
            rec([probe_unit("pkg/switch.py", pad + "delta_probe_helper_1")]),
            MANIFEST)
        assert not out["units"], repr(pad)
        assert out["rejected"], repr(pad)


def test_probe_file_excluded_at_inventory(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "real.py").write_text("def f():\n    return 1\n", encoding="utf-8")
    (root / "ambit_probe_fixture.py").write_text("X = 1\n", encoding="utf-8")
    inv = build_inventory(root, ScanConfig())
    paths = [m["path"] for m in inv["manifest"]]
    assert "real.py" in paths
    assert "ambit_probe_fixture.py" not in paths
    assert "ambit_probe_fixture.py" in inv["skipped_detail"]["excluded_glob"]
