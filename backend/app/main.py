"""FastAPI application factory (CompactAI / NeuralCompact web API).

Run locally::

    python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000

Docs: http://127.0.0.1:8000/docs. The team skeleton's ``/api/*`` endpoints are kept
unchanged in :mod:`backend.app.routers.legacy_api`.
"""

from __future__ import annotations

import logging

from fastapi import Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from . import __version__
from .adapters.agent import AgentAdapter
from .adapters.job_gateway import GatewayAdapter
from .dependencies import build_container, require_auth
from .exceptions import CompactAIError
from .middleware import RequestContextMiddleware, configure_logging
from .routers import artifacts, chat, experiments, health, jobs, legacy_api, replay, runs, templates
from .schemas import ErrorResponse
from .settings import Settings, get_settings

log = logging.getLogger("compactai.api")

# Explicit descriptions keep the generated OpenAPI identical across Python versions
# (http.HTTPStatus phrases changed in 3.13, e.g. 413/422).
ERROR_RESPONSES = {
    400: {"model": ErrorResponse, "description": "Bad request"},
    401: {"model": ErrorResponse, "description": "Authentication required"},
    403: {"model": ErrorResponse, "description": "Forbidden"},
    404: {"model": ErrorResponse, "description": "Not found"},
    409: {"model": ErrorResponse, "description": "Conflict"},
    413: {"model": ErrorResponse, "description": "Request too large"},
    422: {"model": ErrorResponse, "description": "Invalid input"},
    503: {"model": ErrorResponse, "description": "Dependency unavailable"},
}


def _error(request: Request, status: int, code: str, message: str, details: dict | None = None) -> JSONResponse:
    request_id = getattr(request.state, "request_id", None)
    body = {"error": {"code": code, "message": message, "request_id": request_id, "details": details or {}}}
    return JSONResponse(status_code=status, content=body)


def _install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(CompactAIError)
    async def _domain(request: Request, exc: CompactAIError) -> JSONResponse:
        return _error(request, exc.status_code, exc.code, exc.message, exc.details)

    @app.exception_handler(RequestValidationError)
    async def _validation(request: Request, exc: RequestValidationError) -> JSONResponse:
        problems = [
            {"location": ".".join(str(p) for p in err.get("loc", [])), "message": err.get("msg", "invalid")}
            for err in exc.errors()[:20]
        ]
        return _error(request, 422, "invalid_input", "The request is invalid.", {"problems": problems})

    @app.exception_handler(StarletteHTTPException)
    async def _http(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        code = {404: "not_found", 405: "method_not_allowed"}.get(exc.status_code, "http_error")
        message = "Resource not found." if exc.status_code == 404 else str(exc.detail)
        return _error(request, exc.status_code, code, message)

    @app.exception_handler(Exception)
    async def _unexpected(request: Request, exc: Exception) -> JSONResponse:
        # Never leak stack traces, paths or secrets to clients; log the type only.
        log.error("unhandled error", extra={"request_id": getattr(request.state, "request_id", None)}, exc_info=exc)
        return _error(request, 500, "internal_error", "An unexpected error occurred.")


def create_app(
    settings: Settings | None = None,
    *,
    agent: AgentAdapter | None = None,
    gateway: GatewayAdapter | None = None,
) -> FastAPI:
    """Build the CompactAI Backend API.

    ``agent``/``gateway`` can be injected (tests, alternative deployments);
    otherwise they are built from ``settings.agent_mode``/``gateway_mode``.
    """
    settings = settings or get_settings()
    configure_logging()
    app = FastAPI(
        title="CompactAI Backend API",
        version=__version__,
        description=(
            "Results Storage, experiment dashboard data, agent chat and job status for CompactAI "
            "(Team 17). Every scientific value is read from run artifacts and carries provenance."
        ),
        responses=ERROR_RESPONSES,
    )
    app.state.container = build_container(settings, agent=agent, gateway=gateway)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.allowed_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST"],
        allow_headers=["Content-Type", "Authorization", "X-Request-ID", "X-CompactAI-User"],
        expose_headers=["X-Request-ID"],
    )
    app.add_middleware(RequestContextMiddleware, max_body_bytes=settings.max_request_bytes)
    _install_error_handlers(app)

    protected = [Depends(require_auth)]
    app.include_router(health.router)
    for module in (chat, runs, artifacts, templates, jobs, replay, experiments):
        app.include_router(module.router, dependencies=protected)
    app.include_router(legacy_api.router, dependencies=protected)
    _mount_built_frontend(app)
    return app


def _mount_built_frontend(app: FastAPI) -> None:
    """Serve a static build in frontend/dist if one exists (team skeleton behaviour).

    The CompactAI UI is Streamlit (``frontend/app.py``) and produces no dist/, so this is
    normally a no-op; it is kept so an alternative static UI keeps working.
    """
    from pathlib import Path

    from fastapi.responses import FileResponse
    from fastapi.staticfiles import StaticFiles

    dist = Path(__file__).resolve().parents[2] / "frontend" / "dist"
    if not dist.is_dir():
        return
    if (dist / "assets").is_dir():
        app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str) -> FileResponse:
        target = (dist / path).resolve()
        if path and target.is_file() and target.is_relative_to(dist.resolve()):
            return FileResponse(target)
        return FileResponse(dist / "index.html")


def __getattr__(name: str):
    """Lazy module-level ``app`` for ``uvicorn backend.app.main:app``."""
    if name == "app":
        return create_app()
    raise AttributeError(name)
