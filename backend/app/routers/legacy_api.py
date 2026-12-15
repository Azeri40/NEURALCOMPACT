"""The team skeleton's ``/api/*`` contract (frontend/README.md), kept unchanged.

These endpoints were the first version of ``backend/app/main.py`` and are used by
``tests/test_api.py`` and the deployment notes in ``render.yaml``. They delegate to
the shared ``neuralcompact`` package and to the team agent exactly as before; the
new, provenance-carrying API lives at the unprefixed paths (``/runs``, ``/chat``…).

``POST /api/runs`` trains in the API process (CPU, background task) as the skeleton
did. On the AI Academy GPU server, training must go through the Slurm Job Gateway
instead (PDF §10); see docs/ali/integration_contracts.md.
"""

from __future__ import annotations

import os
from typing import Any

from fastapi import APIRouter, BackgroundTasks, HTTPException
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field

router = APIRouter(prefix="/api", tags=["legacy /api (team skeleton)"])


def _nc():
    """Import the shared package lazily so the rest of the API starts without numpy."""
    from neuralcompact import __version__, runs
    from neuralcompact.pipeline import execute_run, prepare_run
    from neuralcompact.templates import get_template, list_templates

    return __version__, runs, execute_run, prepare_run, get_template, list_templates


@router.get("/health")
def health() -> dict[str, Any]:
    version = _nc()[0]
    try:
        import torch  # noqa: F401

        can_train = True
    except ImportError:
        can_train = False
    return {"status": "ok", "version": version, "can_train": can_train,
            "agent_configured": bool(os.environ.get("ANTHROPIC_API_KEY"))}


@router.get("/templates")
def templates() -> list[dict[str, Any]]:
    return [t.summary() for t in _nc()[5]().values()]


@router.get("/templates/{name}")
def template(name: str) -> dict[str, Any]:
    try:
        tpl = _nc()[4](name)
    except KeyError as e:
        raise HTTPException(404, str(e)) from None
    readme = tpl.root / "README.md"
    return {"summary": tpl.summary(), "spec": tpl.spec,
            "readme": readme.read_text() if readme.exists() else None}


class RunRequest(BaseModel):
    template: str
    data_source: str | None = None
    data_options: dict[str, Any] = Field(default_factory=dict)
    model: dict[str, Any] = Field(default_factory=dict)
    training: dict[str, Any] = Field(default_factory=dict)


@router.post("/runs", status_code=202)
def start_run(req: RunRequest, background: BackgroundTasks) -> dict[str, Any]:
    """Start training + benchmark in the background; poll GET /api/runs/{id} until
    ``status`` is ``completed`` or ``failed``."""
    _, _, execute_run, prepare_run, _, _ = _nc()
    try:
        record = prepare_run(req.template, req.data_source, req.data_options,
                             req.model or None, req.training or None)
    except KeyError as e:
        raise HTTPException(404, str(e)) from None
    background.add_task(execute_run, record)
    return {"id": record["id"], "status": record["status"]}


@router.get("/runs")
def list_all_runs(template: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
    return _nc()[1].list_runs(template, limit)


@router.get("/runs/{run_id}")
def get_run(run_id: str) -> dict[str, Any]:
    try:
        return _nc()[1].get_run(run_id)
    except KeyError:
        raise HTTPException(404, f"run {run_id} not found") from None


@router.get("/runs/{run_id}/verilog-a", response_class=PlainTextResponse)
def get_verilog_a(run_id: str) -> str:
    runs = _nc()[1]
    try:
        runs.get_run(run_id)
    except KeyError:
        raise HTTPException(404, f"run {run_id} not found") from None
    path = runs.runs_dir() / run_id / "model.va"
    if not path.exists():
        raise HTTPException(404, "no Verilog-A export for this run")
    return path.read_text()


class LegacyChatRequest(BaseModel):
    message: str
    history: list[dict[str, Any]] = Field(default_factory=list,
                                          description="Prior turns as {role, content} text messages")


@router.post("/agent/chat")
def chat(req: LegacyChatRequest) -> dict[str, Any]:
    """Ask the agent a device question. Response: answer text, the run ids it produced or used,
    a tool-call trace, and any numbers in the answer not found in tool results."""
    if not os.environ.get("ANTHROPIC_API_KEY"):
        raise HTTPException(503, "agent not configured: set ANTHROPIC_API_KEY")
    from ..agent.orchestrator import run_agent

    return run_agent(req.message, req.history)
