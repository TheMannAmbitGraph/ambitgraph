"""The Finances cost model: the money math the Cockpit (the shell,
`shell.py`) needs.

This module lives at ambitgraph/cockpit.py and reaches one other file in the
project — ambitgraph/config.py, for DEFAULT_MODELS (the model each run stage
bills at unless the run names its own).

Method discipline: the meter's token counts are MEASURED
(instrument: the workflow budget counters, harvested per stage); the dollar
figures computed here are MODELED (tokens × a dated public price sheet) and
are never presented as a paid cost.
"""
from .config import DEFAULT_MODELS   # ambitgraph/config.py

# Anthropic API list rates, $ per MTok (in, out), from the published price sheet
RATES = {"opus": (5.0, 25.0), "sonnet": (3.0, 15.0), "haiku": (1.0, 5.0)}


def estimate_cost(meter: dict | None, models: dict | None):
    """The run's MODELED dollar cost as (total, per-stage rows), at list rates.

    Walks the run's token meter one stage at a time: for each stage it settles
    which model billed the stage (the run's own override if it named one, else
    the stage's default from DEFAULT_MODELS), looks up that model's input and
    output rates, splits the stage's tokens into input and output, costs each
    side at its rate, and adds the stage to the running total. Returns
    (None, []) when the run was never metered — no cost is modeled from no
    measurement.
    """
    if not meter or not meter.get("stages"):
        return None, []
    rows, total = [], 0.0
    for stage, stage_tokens in meter["stages"].items():
        # the model that billed this stage: the run's override wins over the
        # stage default, and the default's other fields survive the merge.
        default_model = DEFAULT_MODELS.get(stage, {"model": "sonnet"})
        model = {**default_model, **((models or {}).get(stage) or {})}["model"]
        rate_in, rate_out = RATES.get(model, RATES["sonnet"])
        output_tok = stage_tokens.get("output_tokens", 0)
        total_tok = stage_tokens.get("total_tokens", 0)
        # input tokens are the total minus the output side (never below zero);
        # list rates are $ per MTok, so the summed figure is divided by a million.
        cost = (max(0, total_tok - output_tok) * rate_in
                + output_tok * rate_out) / 1e6
        rows.append({"stage": stage, "model": model, "total_tokens": total_tok,
                     "output_tokens": output_tok, "cost": round(cost, 2)})
        total += cost
    return round(total, 2), rows
