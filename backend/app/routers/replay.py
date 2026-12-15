"""Offline replay of completed runs."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Path

from ..dependencies import Container, get_container
from ..schemas import RUN_ID_PATTERN, ReplayResponse

router = APIRouter(tags=["replay"])


@router.get(
    "/runs/{run_id}/replay",
    response_model=ReplayResponse,
    summary="Recorded events of a completed run (no agent, no GPU)",
)
def replay(run_id: Annotated[str, Path(pattern=RUN_ID_PATTERN)], container: Container = Depends(get_container)) -> ReplayResponse:
    return container.replay.replay(run_id)
