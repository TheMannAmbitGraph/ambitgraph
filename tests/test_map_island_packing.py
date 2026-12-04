"""A gap instrument for placed squares, and its liveness control.

The minimum gap between any two squares is RE-DERIVED here, never taken from
the code that places them, so a check built on it cannot pass by sharing the
code it judges.
"""
import pytest


def _pairwise_min_gap(placements, span):
    """Independent re-derivation: the minimum Chebyshev gap between
    any two squares, in RAW units (scaled back by span)."""
    raw = [(x * span, y * span, s * span) for (x, y, s) in placements]
    best = None
    for i in range(len(raw)):
        xi, yi, si = raw[i]
        for j in range(i + 1, len(raw)):
            xj, yj, sj = raw[j]
            gap_x = xj - (xi + si) if xj >= xi else xi - (xj + sj)
            gap_y = yj - (yi + si) if yj >= yi else yi - (yj + sj)
            gap = max(gap_x, gap_y)
            if best is None or gap < best:
                best = gap
    return best


def test_the_gap_instrument_can_see_a_violation():
    """Proves the measurement CAN fire before any pass of it is
    trusted: two touching synthetic squares must measure gap 0.0, and
    two overlapping ones a negative gap. Revert story: none (this IS
    the instrument's own liveness proof)."""
    touching = [(0.0, 0.0, 0.5), (0.5, 0.0, 0.25)]
    overlapping = [(0.0, 0.0, 0.5), (0.25, 0.0, 0.5)]
    assert _pairwise_min_gap(touching, 1.0) == pytest.approx(0.0, abs=1e-12)
    assert _pairwise_min_gap(overlapping, 1.0) < 0.0

