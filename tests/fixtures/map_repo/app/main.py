"""Entry point: one import that resolves, one that never will."""
import app.helpers
import requests


def run_report(rows):
    """Fold the helper over rows."""
    return [app.helpers.shout(r) for r in rows]
