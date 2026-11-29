"""Run store: every experiment writes one immutable record the agent can cite.

Layout::

    runs/<run_id>/
        run.json         config, status, metrics (the benchmark report), timings
        model.json       exported network params (torch-free inference)
        model.va         Verilog-A export
"""

from __future__ import annotations

import json
import os
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np


def runs_dir() -> Path:
    d = Path(os.environ.get("NC_RUNS_DIR", "runs"))
    d.mkdir(parents=True, exist_ok=True)
    return d


def _jsonable(o: Any) -> Any:
    if isinstance(o, dict):
        return {str(k): _jsonable(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_jsonable(v) for v in o]
    if isinstance(o, np.generic):
        o = o.item()
    if isinstance(o, float) and not np.isfinite(o):
        return None  # JSON has no NaN/inf
    if isinstance(o, np.ndarray):
        return _jsonable(o.tolist())
    return o


def new_run(template: str, config: dict[str, Any]) -> dict[str, Any]:
    run_id = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:6]
    record = {
        "id": run_id,
        "template": template,
        "config": config,
        "status": "running",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "metrics": None,
        "error": None,
    }
    (runs_dir() / run_id).mkdir()
    save_run(record)
    return record


def save_run(record: dict[str, Any]) -> None:
    path = runs_dir() / record["id"] / "run.json"
    path.write_text(json.dumps(_jsonable(record), indent=2))


def write_artifact(run_id: str, name: str, content: str) -> str:
    path = runs_dir() / run_id / name
    path.write_text(content)
    return name


def get_run(run_id: str) -> dict[str, Any]:
    if not run_id or "/" in run_id or ".." in run_id:
        raise KeyError(run_id)
    path = runs_dir() / run_id / "run.json"
    if not path.exists():
        raise KeyError(run_id)
    return json.loads(path.read_text())


def list_runs(template: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
    out = []
    for p in sorted(runs_dir().glob("*/run.json"), reverse=True):
        rec = json.loads(p.read_text())
        if template and rec["template"] != template:
            continue
        out.append({k: rec.get(k) for k in ("id", "template", "status", "created_at")})
        if len(out) >= limit:
            break
    return out
