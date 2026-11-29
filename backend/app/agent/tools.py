"""Tools the agent may call. The agent has no other way to produce numbers: every figure in
an answer must come from one of these results, and every experiment is a logged run."""

from __future__ import annotations

import json
from typing import Any

from neuralcompact import runs
from neuralcompact.pipeline import run_experiment
from neuralcompact.templates import get_template, list_templates

# Cap agent-launched training so one chat message can't monopolise the server.
MAX_AGENT_EPOCHS = 2000

TOOLS: list[dict[str, Any]] = [
    {
        "name": "list_templates",
        "description": "List available device templates (FinFET, RRAM, ...) with their inputs, "
                       "outputs, data sources, physics constraints and benchmark metrics.",
        "input_schema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "describe_template",
        "description": "Full spec of one device template: model, constraints, training and "
                       "benchmark configuration.",
        "input_schema": {
            "type": "object",
            "properties": {"template": {"type": "string"}},
            "required": ["template"],
            "additionalProperties": False,
        },
    },
    {
        "name": "run_experiment",
        "description": "Train a physics-constrained neural compact model for a template and run "
                       "its standard benchmark. Returns the run id and the logged metrics. "
                       "Takes seconds to minutes.",
        "input_schema": {
            "type": "object",
            "properties": {
                "template": {"type": "string"},
                "data_source": {"type": "string",
                                "description": "One of the template's data sources; omit for default."},
                "epochs": {"type": "integer", "minimum": 1, "maximum": MAX_AGENT_EPOCHS},
                "hidden": {"type": "array", "items": {"type": "integer", "minimum": 1},
                           "description": "Hidden layer widths, e.g. [64, 64]."},
                "learning_rate": {"type": "number"},
            },
            "required": ["template"],
            "additionalProperties": False,
        },
    },
    {
        "name": "get_run",
        "description": "Fetch a logged run (config, status, metrics) by id.",
        "input_schema": {
            "type": "object",
            "properties": {"run_id": {"type": "string"}},
            "required": ["run_id"],
            "additionalProperties": False,
        },
    },
    {
        "name": "list_runs",
        "description": "List recent runs, optionally for one template.",
        "input_schema": {
            "type": "object",
            "properties": {"template": {"type": "string"}},
            "additionalProperties": False,
        },
    },
]


def _brief_run(rec: dict[str, Any]) -> dict[str, Any]:
    keep = ("id", "template", "status", "error", "config", "metrics", "data", "wall_seconds")
    out = {k: rec.get(k) for k in keep if k in rec}
    if isinstance(out.get("metrics"), dict):
        out["metrics"] = {k: v for k, v in out["metrics"].items() if k != "loop"}  # bulky arrays
    return out


def execute(name: str, args: dict[str, Any]) -> tuple[dict[str, Any], str | None]:
    """Run a tool. Returns (result, run_id_if_any). Raises on bad input."""
    if name == "list_templates":
        return {"templates": [t.summary() for t in list_templates().values()]}, None
    if name == "describe_template":
        return get_template(args["template"]).spec, None
    if name == "run_experiment":
        train = {}
        if "epochs" in args:
            train["epochs"] = min(int(args["epochs"]), MAX_AGENT_EPOCHS)
        if "learning_rate" in args:
            train["lr"] = float(args["learning_rate"])
        model = {"hidden": [int(h) for h in args["hidden"]]} if args.get("hidden") else None
        rec = run_experiment(args["template"], data_source=args.get("data_source"),
                             model_overrides=model, train_overrides=train or None)
        return _brief_run(rec), rec["id"]
    if name == "get_run":
        rec = runs.get_run(args["run_id"])
        return _brief_run(rec), rec["id"]
    if name == "list_runs":
        return {"runs": runs.list_runs(args.get("template"))}, None
    raise KeyError(f"unknown tool {name}")


def to_text(result: dict[str, Any]) -> str:
    return json.dumps(result, default=str)
