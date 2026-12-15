"""Job status (read-only jobs.db), GPU budget and authorised cancellation."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query

from ..dependencies import Container, get_container, get_requester
from ..schemas import (
    JOB_ID_PATTERN,
    RUN_ID_PATTERN,
    BudgetStatus,
    CancelRequest,
    CancelResponse,
    JobDetail,
    JobSummary,
    PaginatedResponse,
    RunStatus,
)

router = APIRouter(tags=["jobs"])


@router.get("/jobs", response_model=PaginatedResponse[JobSummary], summary="CompactAI jobs from the Gateway ledger")
def list_jobs(
    container: Container = Depends(get_container),
    state: RunStatus | None = None,
    run_id: Annotated[str | None, Query(pattern=RUN_ID_PATTERN)] = None,
    active: bool = False,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> PaginatedResponse[JobSummary]:
    return container.jobs.list_jobs(
        state=state.value if state else None, run_id=run_id, active_only=active, limit=limit, offset=offset
    )


@router.get("/jobs/budget", response_model=BudgetStatus, summary="Remaining GPU budget (from the Gateway only)")
def budget(container: Container = Depends(get_container)) -> BudgetStatus:
    return container.jobs.budget()


@router.get("/jobs/{job_id}", response_model=JobDetail, summary="Job status, progress and log tail")
def get_job(
    job_id: Annotated[str, Path(pattern=JOB_ID_PATTERN)],
    container: Container = Depends(get_container),
    requester: str = Depends(get_requester),
) -> JobDetail:
    return container.jobs.get_job(job_id, requester)


@router.post(
    "/runs/{run_id}/cancel",
    response_model=CancelResponse,
    tags=["runs"],
    summary="Cancel the run's active job through the approved Job Gateway",
    description="Allowed only for active CompactAI jobs recorded in jobs.db and owned by the requester. Never runs scancel directly.",
)
def cancel_run(
    run_id: Annotated[str, Path(pattern=RUN_ID_PATTERN)],
    body: CancelRequest,
    container: Container = Depends(get_container),
    requester: str = Depends(get_requester),
) -> CancelResponse:
    return container.jobs.cancel_run(run_id, body, requester)
