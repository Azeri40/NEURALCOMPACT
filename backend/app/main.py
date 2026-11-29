"""NeuralCompact web API.

Run locally:   uvicorn backend.app.main:app --reload
Docs:          http://localhost:8000/docs
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from fastapi import BackgroundTasks, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from neuralcompact import __version__, runs
from neuralcompact.pipeline import execute_run, prepare_run
from neuralcompact.templates import get_template, list_templates

app = FastAPI(title="NeuralCompact API", version=__version__)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in os.environ.get("NC_CORS_ORIGINS", "*").split(",") if o.strip()],
    allow_methods=["*"],
    allow_headers=["*"],
)


# --------------------------------------------------------------------------- health
@app.get("/api/health")
def health() -> dict[str, Any]:
    try:
        import torch  # noqa: F401
        can_train = True
    except ImportError:
        can_train = False
    return {"status": "ok", "version": __version__, "can_train": can_train,
            "agent_configured": bool(os.environ.get("ANTHROPIC_API_KEY"))}


# --------------------------------------------------------------------------- templates
@app.get("/api/templates")
def templates() -> list[dict[str, Any]]:
    return [t.summary() for t in list_templates().values()]


@app.get("/api/templates/{name}")
def template(name: str) -> dict[str, Any]:
    try:
        tpl = get_template(name)
    except KeyError as e:
        raise HTTPException(404, str(e))
    readme = tpl.root / "README.md"
    return {"summary": tpl.summary(), "spec": tpl.spec,
            "readme": readme.read_text() if readme.exists() else None}


# --------------------------------------------------------------------------- runs
class RunRequest(BaseModel):
    template: str
    data_source: str | None = None
    data_options: dict[str, Any] = Field(default_factory=dict)
    model: dict[str, Any] = Field(default_factory=dict)
    training: dict[str, Any] = Field(default_factory=dict)


@app.post("/api/runs", status_code=202)
def start_run(req: RunRequest, background: BackgroundTasks) -> dict[str, Any]:
    """Start training + benchmark in the background; poll GET /api/runs/{id} until
    ``status`` is ``completed`` or ``failed``."""
    try:
        record = prepare_run(req.template, req.data_source, req.data_options,
                             req.model or None, req.training or None)
    except KeyError as e:
        raise HTTPException(404, str(e))
    background.add_task(execute_run, record)
    return {"id": record["id"], "status": record["status"]}


@app.get("/api/runs")
def list_all_runs(template: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
    return runs.list_runs(template, limit)


@app.get("/api/runs/{run_id}")
def get_run(run_id: str) -> dict[str, Any]:
    try:
        return runs.get_run(run_id)
    except KeyError:
        raise HTTPException(404, f"run {run_id} not found")


@app.get("/api/runs/{run_id}/verilog-a", response_class=PlainTextResponse)
def get_verilog_a(run_id: str) -> str:
    try:
        runs.get_run(run_id)
    except KeyError:
        raise HTTPException(404, f"run {run_id} not found")
    path = runs.runs_dir() / run_id / "model.va"
    if not path.exists():
        raise HTTPException(404, "no Verilog-A export for this run")
    return path.read_text()


# --------------------------------------------------------------------------- agent
class ChatRequest(BaseModel):
    message: str
    history: list[dict[str, Any]] = Field(default_factory=list,
                                          description="Prior turns as {role, content} text messages")


@app.post("/api/agent/chat")
def chat(req: ChatRequest) -> dict[str, Any]:
    """Ask the agent a device question. Response: answer text, the run ids it produced or used,
    a tool-call trace, and any numbers in the answer not found in tool results."""
    if not os.environ.get("ANTHROPIC_API_KEY"):
        raise HTTPException(503, "agent not configured: set ANTHROPIC_API_KEY")
    from .agent.orchestrator import run_agent

    return run_agent(req.message, req.history)


# --------------------------------------------------------------------------- frontend
# If the UI is built into frontend/dist, serve it from the same service (one Render service).
_DIST = Path(__file__).resolve().parents[2] / "frontend" / "dist"
if _DIST.exists():
    if (_DIST / "assets").exists():
        app.mount("/assets", StaticFiles(directory=_DIST / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str) -> FileResponse:
        f = (_DIST / path).resolve()
        if path and f.is_file() and f.is_relative_to(_DIST.resolve()):
            return FileResponse(f)
        return FileResponse(_DIST / "index.html")
