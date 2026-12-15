"""Liveness, readiness and capability endpoints. They never expose paths or secrets."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from .. import __version__
from ..adapters.contracts import shared_evaluation_schemas_available, shared_experiment_config
from ..dependencies import Container, get_container
from ..schemas import CapabilitiesResponse, ComponentStatus, HealthResponse, ReadyResponse

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthResponse, summary="Liveness check")
def health(container: Container = Depends(get_container)) -> HealthResponse:
    return HealthResponse(version=__version__, mode=container.settings.mode)


@router.get("/ready", response_model=ReadyResponse, summary="Readiness of storage, agent and Job Gateway")
def ready(container: Container = Depends(get_container)) -> ReadyResponse:
    settings = container.settings
    components = {
        "runs_storage": ComponentStatus(
            status="ok" if container.store.is_available() else "unavailable",
            detail=None if container.store.is_available() else "Runs directory is not accessible.",
        ),
        "device_templates": ComponentStatus(
            status="ok" if container.templates.is_available() else "unavailable",
            detail=None if container.templates.is_available() else "Device template library not found.",
        ),
        "agent": _agent_status(container),
        "job_ledger": ComponentStatus(
            status="ok" if container.jobs.is_available() else "unavailable",
            detail=None if container.jobs.is_available() else "jobs.db is not reachable.",
        ),
        "job_gateway": ComponentStatus(
            status="disabled" if settings.gateway_mode == "disabled" else ("ok" if container.gateway.is_available() else "unavailable"),
            detail="Cancellation and submission are disabled." if settings.gateway_mode == "disabled" else None,
        ),
    }
    degraded = components["runs_storage"].status != "ok"
    return ReadyResponse(status="degraded" if degraded else "ready", version=__version__, mode=settings.mode, components=components)


def _agent_status(container: Container) -> ComponentStatus:
    mode = container.agent.mode
    if mode == "disabled":
        return ComponentStatus(status="disabled", detail="Agent unavailable — live integration is not currently connected.")
    if mode == "dev":
        return ComponentStatus(status="ok", detail="DEVELOPMENT adapter (not a live LLM agent).")
    available = container.agent.is_available()
    return ComponentStatus(
        status="ok" if available else "unavailable",
        detail=f"mode={mode}" if available else "Agent unavailable — live integration is not currently connected.",
    )


@router.get("/capabilities", response_model=CapabilitiesResponse, summary="What this deployment can do")
def capabilities(container: Container = Depends(get_container)) -> CapabilitiesResponse:
    settings = container.settings
    gateway_ok = container.gateway.is_available()
    return CapabilitiesResponse(
        version=__version__,
        mode=settings.mode,
        agent_mode=container.agent.mode,
        agent_available=container.agent.mode != "disabled" and container.agent.is_available(),
        gateway_available=gateway_ok,
        cancellation_supported=gateway_ok,
        structured_submission_supported=gateway_ok,
        shared_experiment_config=shared_experiment_config() is not None,
        shared_evaluation_schemas=shared_evaluation_schemas_available(),
        auth_required=settings.api_token is not None,
    )
