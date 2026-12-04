"""ambit_map/registry.py -- display_kind_groups, the group-fold cell rule
that turns a run of related edge kinds into deduplicated display labels."""
from ambit_map import registry as reg

# ===========================================================================
# KIND_DISPLAY and display_kind_groups: the group-fold cell rule that
# collapses a run of related kinds into one display label without losing
# first-sight ordering or introducing a duplicate.
# ===========================================================================


def test_display_kind_groups_dedupes_and_preserves_first_sight_order():
    out = reg.display_kind_groups(
        ["include/import.js", "include/static", "include/import.py", "calls"])
    assert out == ("imports", "calls")

