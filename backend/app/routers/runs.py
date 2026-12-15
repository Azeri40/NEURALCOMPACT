"""Experiment endpoints: list, detail, config, loss, metrics, physics, benchmark, simulation, compare."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query

from ..dependencies import Container, get_container
from ..schemas import (
    RUN_ID_PATTERN,
    BenchmarkResponse,
    ComparisonRequest,
    ComparisonResponse,
    ConfigResponse,
    LossResponse,
    MetricsResponse,
    PaginatedResponse,
    PhysicsResponse,
    RunDetail,
    RunStatus,
    RunSummary,
    SimulationResponse,
)
from ..services.run_service import SortKey

router = APIRouter(tags=["runs"])
RunIdPath = Annotated[str, Path(pattern=RUN_ID_PATTERN, max_length=128, description="Run identifier")]


@router.get("/runs", response_model=PaginatedResponse[RunSummary], summary="List experiment runs")
def list_runs(
    container: Container = Depends(get_container),
    template: Annotated[str | None, Query(pattern=r"^[a-z0-9_]{1,64}$")] = None,
    model: Annotated[str | None, Query(pattern=r"^[a-z0-9_]{1,40}$")] = None,
    status: RunStatus | None = None,
    q: Annotated[str | None, Query(max_length=100)] = None,
    since: datetime | None = None,
    until: datetime | None = None,
    sort: SortKey = "created_at",
    order: Annotated[str, Query(pattern="^(asc|desc)$")] = "desc",
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0, le=100_000)] = 0,
) -> PaginatedResponse[RunSummary]:
    filters = {"template": template, "model": model, "status": status.value if status else None, "q": q, "since": since, "until": until}
    filters = {k: v for k, v in filters.items() if v}
    return container.runs.list_runs(filters=filters, sort=sort, descending=order == "desc", limit=limit, offset=offset)


@router.post("/runs/compare", response_model=ComparisonResponse, summary="Compare 2–8 runs (no ranking)")
def compare_runs(body: ComparisonRequest, container: Container = Depends(get_container)) -> ComparisonResponse:
    return container.comparison.compare(body.run_ids)


@router.get("/runs/{run_id}", response_model=RunDetail, summary="Run metadata and configuration")
def get_run(run_id: RunIdPath, container: Container = Depends(get_container)) -> RunDetail:
    return container.runs.detail(run_id)


@router.get("/runs/{run_id}/config", response_model=ConfigResponse, summary="Validated ExperimentConfig (config.yaml)")
def get_config(run_id: RunIdPath, container: Container = Depends(get_container)) -> ConfigResponse:
    return container.runs.config(run_id)


@router.get("/runs/{run_id}/loss", response_model=LossResponse, summary="Training/validation loss (metrics.jsonl)")
def get_loss(run_id: RunIdPath, container: Container = Depends(get_container)) -> LossResponse:
    return container.runs.loss(run_id)


@router.get("/runs/{run_id}/metrics", response_model=MetricsResponse, summary="benchmark.json + physics_report.json")
def get_metrics(run_id: RunIdPath, container: Container = Depends(get_container)) -> MetricsResponse:
    return container.metrics.metrics(run_id)


@router.get("/runs/{run_id}/physics", response_model=PhysicsResponse, summary="Physics validation report")
def get_physics(run_id: RunIdPath, container: Container = Depends(get_container)) -> PhysicsResponse:
    return container.metrics.physics(run_id)


@router.get("/runs/{run_id}/benchmark", response_model=BenchmarkResponse, summary="Accuracy, figures of merit, latency")
def get_benchmark(run_id: RunIdPath, container: Container = Depends(get_container)) -> BenchmarkResponse:
    return container.metrics.benchmark(run_id)


@router.get("/runs/{run_id}/simulation", response_model=SimulationResponse, summary="Verilog-A export and SPICE reports")
def get_simulation(run_id: RunIdPath, container: Container = Depends(get_container)) -> SimulationResponse:
    return container.metrics.simulation(run_id)
