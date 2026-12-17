"""CompactAI Python bridge — the scientific side of the Java backend.

The Java research-service owns the application API. Everything that must stay in Python
(Ruslan's ``agent.loop.run_agent``, ``slurm.gateway``, ``tools.registry``, the shared
``ExperimentConfig`` schema, and later scientific services) is reached through this small,
**localhost-only** service with validated JSON contracts:

    GET  /internal/health                    capabilities (which Python modules are importable)
    POST /internal/agent/run                 run_agent(question, session) -> raw AgentResult
    POST /internal/experiments/validate      ExperimentConfig validation (shared schema or compat)
    POST /internal/gateway/validate          tools.registry validate_experiment_config
    POST /internal/gateway/cancel            Gateway.cancel(job_id, requester)
    POST /internal/gateway/submit            Gateway.submit(spec)
    GET  /internal/gateway/budget            budget_remaining_minutes()
    GET  /internal/gateway/log-tail/{job_id}
    POST /internal/knowledge/reindex         incremental re-index of the materials folder (Fizi's knowledge)
    POST /internal/materials/analysis        deterministic analysis of one materials dataset (backend/knowledge/analysis.py)
    POST /internal/materials/export          original rows of one dataset group as CSV text

Run:  python -m uvicorn backend.python_bridge.app:app --host 127.0.0.1 --port 8001
It refuses to bind to a non-loopback address, and checks ``X-Bridge-Token`` when
``COMPACTAI_BRIDGE_TOKEN`` is set (the launcher always sets one).
"""

from __future__ import annotations

import concurrent.futures
import hmac
import importlib
import json
import logging
import os
import re
from typing import Annotated, Any

from fastapi import Depends, FastAPI, Header, HTTPException, Path
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from backend.app.adapters.agent import DirectAgent, _to_mapping
from backend.app.adapters.contracts import shared_evaluation_schemas_available, shared_experiment_config, validate_config
from backend.app.adapters.job_gateway import DirectGateway
from backend.app.exceptions import CompactAIError
from backend.app.schemas import ChatMessage, ChatRequest
from backend.app.security import redact_obj

log = logging.getLogger("compactai.bridge")
TOKEN = os.environ.get("COMPACTAI_BRIDGE_TOKEN") or None
AGENT_TIMEOUT_S = float(os.environ.get("COMPACTAI_AGENT_TIMEOUT_S", "120"))
JOBS_DB = os.environ.get("COMPACTAI_JOBS_DB_PATH") or os.path.join(os.environ.get("COMPACTAI_TEAM_DIR", "."), "slurm", "jobs.db")
GATEWAY_ENABLED = os.environ.get("COMPACTAI_GATEWAY_MODE", "disabled") == "direct"

app = FastAPI(title="CompactAI Python bridge (internal)", version="1.0.0", docs_url=None, redoc_url=None, openapi_url=None)
_agent = DirectAgent(AGENT_TIMEOUT_S)
_gateway = DirectGateway(JOBS_DB) if GATEWAY_ENABLED else None
_executor = concurrent.futures.ThreadPoolExecutor(max_workers=2, thread_name_prefix="agent")


def require_token(x_bridge_token: str | None = Header(None)) -> None:
    if TOKEN is None:
        return
    if not x_bridge_token or not hmac.compare_digest(x_bridge_token.encode(), TOKEN.encode()):
        raise HTTPException(status_code=401, detail="bridge token required")


@app.exception_handler(CompactAIError)
async def _domain(_, exc: CompactAIError) -> JSONResponse:
    return JSONResponse(status_code=exc.status_code, content={"code": exc.code, "message": exc.message})


def _importable(module: str) -> bool:
    try:
        importlib.import_module(module)
    except Exception:  # noqa: BLE001 - any import failure means "not available"
        return False
    return True


@app.get("/internal/health", dependencies=[Depends(require_token)])
def health() -> dict[str, Any]:
    return {
        "status": "ok",
        "agent": _agent.is_available(),
        "gateway": bool(_gateway and _gateway.is_available()),
        "shared_experiment_config": shared_experiment_config() is not None,
        "shared_evaluation_schemas": shared_evaluation_schemas_available(),
    }


class AgentRun(BaseModel):
    model_config = ConfigDict(extra="forbid")
    request_id: Annotated[str, StringConstraints(pattern=r"^req-[A-Za-z0-9_\-]{8,72}$")]
    question: Annotated[str, StringConstraints(min_length=1, max_length=4000)]
    session_id: Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_\-]{1,64}$")] = "default"
    history: list[ChatMessage] = Field(default_factory=list, max_length=20)


@app.post("/internal/agent/run", dependencies=[Depends(require_token)])
def run_agent(body: AgentRun) -> dict[str, Any]:
    """Calls Ruslan's agent and returns its raw result; the Java side validates and normalises it."""
    func = _agent._load()  # raises AgentUnavailableError (503) when agent.loop is not importable
    request = ChatRequest(question=body.question, session_id=body.session_id, history=body.history)
    args, kwargs = _agent._build_call(func, request)
    future = _executor.submit(func, *args, **kwargs)
    try:
        result = future.result(timeout=AGENT_TIMEOUT_S)
    except concurrent.futures.TimeoutError:
        return JSONResponse(status_code=504, content={"code": "agent_timeout", "message": "The agent did not answer in time."})
    except Exception as exc:  # noqa: BLE001 - the agent's own failure surfaces as an error, never a fake answer
        log.warning("agent raised %s", type(exc).__name__)
        return JSONResponse(status_code=502, content={"code": "agent_failed", "message": type(exc).__name__})
    mapping = _to_mapping(result)
    return {"result": redact_obj(json.loads(json.dumps(mapping, default=str)))}


class ConfigBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    config: dict[str, Any]


@app.post("/internal/experiments/validate", dependencies=[Depends(require_token)])
def validate(body: ConfigBody) -> dict[str, Any]:
    valid, errors, normalized, source = validate_config(body.config)
    return {"valid": valid, "errors": errors, "normalized_config": normalized, "schema_source": source}


def _gw() -> DirectGateway:
    if _gateway is None or not _gateway.is_available():
        raise HTTPException(status_code=503, detail="gateway unavailable")
    return _gateway


@app.post("/internal/gateway/validate", dependencies=[Depends(require_token)])
def gateway_validate(body: ConfigBody) -> dict[str, Any]:
    result = _gw().validate(body.config)
    return {"result": json.loads(json.dumps(result, default=str)) if result is not None else None}


class CancelBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    job_id: Annotated[str, StringConstraints(pattern=r"^[0-9]{1,12}(_[0-9]{1,6})?$")]
    requester: Annotated[str, StringConstraints(pattern=r"^[a-z]{2,8}$")]
    reason: Annotated[str, StringConstraints(min_length=3, max_length=200)]


@app.post("/internal/gateway/cancel", dependencies=[Depends(require_token)])
def gateway_cancel(body: CancelBody) -> dict[str, Any]:
    return {"cancelled": _gw().cancel(body.job_id, body.requester, body.reason)}


class SubmitBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    normalized_config: dict[str, Any]
    validation_token: Annotated[str, StringConstraints(pattern=r"^val-[0-9a-f]{16}$")]
    requester: Annotated[str, StringConstraints(pattern=r"^[a-z]{2,8}$")]


@app.post("/internal/gateway/submit", dependencies=[Depends(require_token)])
def gateway_submit(body: SubmitBody) -> dict[str, Any]:
    record = _gw().submit(body.normalized_config, body.validation_token, body.requester)
    return {"record": json.loads(json.dumps(record, default=str))}


@app.get("/internal/gateway/budget", dependencies=[Depends(require_token)])
def gateway_budget() -> dict[str, Any]:
    if _gateway is None:
        return {"available": False, "message": "Job Gateway is not configured."}
    return _gateway.budget().model_dump()


_index_lock = __import__("threading").Lock()


@app.post("/internal/knowledge/reindex", dependencies=[Depends(require_token)])
def knowledge_reindex() -> dict[str, Any]:
    """Re-indexes changed files only; materials/ is read, never written."""
    from backend.knowledge import ingest

    if not _index_lock.acquire(blocking=False):
        raise HTTPException(status_code=409, detail="indexing already running")
    try:
        materials = ingest.default_materials()
        if not materials.is_dir():
            raise HTTPException(status_code=404, detail="materials folder not found")
        return ingest.index(materials, ingest.default_db(), log=lambda *_: None)
    finally:
        _index_lock.release()


class AnalysisRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    dataset: Annotated[str, StringConstraints(pattern=r"^[a-z0-9_]{1,80}$")]
    group: Annotated[str, StringConstraints(max_length=120)] = "all"
    params: dict[Annotated[str, StringConstraints(pattern=r"^[a-z_]{1,24}$")], Annotated[str, StringConstraints(max_length=40)]] = Field(default_factory=dict, max_length=8)


@app.post("/internal/materials/analysis", dependencies=[Depends(require_token)])
def materials_analysis(req: AnalysisRequest) -> dict[str, Any]:
    from backend.knowledge import analysis, ingest

    try:
        return analysis.analyze(ingest.default_db(), req.dataset, req.group, dict(req.params))
    except analysis.AnalysisError as e:
        raise HTTPException(status_code=400, detail=str(e)) from None


@app.post("/internal/materials/export", dependencies=[Depends(require_token)])
def materials_export(req: AnalysisRequest) -> dict[str, Any]:
    from backend.knowledge import analysis, ingest

    try:
        name, text = analysis.export_csv(ingest.default_db(), req.dataset, req.group)
    except analysis.AnalysisError as e:
        raise HTTPException(status_code=400, detail=str(e)) from None
    return {"filename": name, "csv": text}


@app.get("/internal/gateway/log-tail/{job_id}", dependencies=[Depends(require_token)])
def gateway_log_tail(job_id: Annotated[str, Path(pattern=r"^[0-9]{1,12}(_[0-9]{1,6})?$")], n_lines: int = 50) -> dict[str, Any]:
    if _gateway is None:
        return {"lines": None}
    return {"lines": _gateway.log_tail(job_id, max(1, min(n_lines, 50)))}


def main() -> None:  # pragma: no cover - manual entry point
    import uvicorn

    host = os.environ.get("COMPACTAI_BRIDGE_HOST", "127.0.0.1")
    if host not in {"127.0.0.1", "localhost", "::1"} or re.search(r"[^0-9a-z.:]", host):
        raise SystemExit("The Python bridge only binds to localhost.")
    uvicorn.run(app, host=host, port=int(os.environ.get("COMPACTAI_BRIDGE_PORT", "8001")))


if __name__ == "__main__":  # pragma: no cover
    main()
