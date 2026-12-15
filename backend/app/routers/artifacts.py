"""Artifact manifest, safe download and CSV-table endpoints."""

from __future__ import annotations

from typing import Annotated
from urllib.parse import quote

from fastapi import APIRouter, Depends, Path, Query
from fastapi.responses import StreamingResponse

from ..dependencies import Container, get_container
from ..schemas import RUN_ID_PATTERN, ArtifactManifest, TableResponse

router = APIRouter(tags=["artifacts"])
RunIdPath = Annotated[str, Path(pattern=RUN_ID_PATTERN, max_length=128)]
INLINE_TYPES = {"image/png", "image/jpeg", "application/json", "text/csv"}


@router.get("/runs/{run_id}/artifacts", response_model=ArtifactManifest, summary="Artifact manifest and completeness")
def list_artifacts(
    run_id: RunIdPath,
    container: Container = Depends(get_container),
    hashes: Annotated[bool, Query(description="Compute SHA-256 for every servable artifact")] = False,
) -> ArtifactManifest:
    return container.artifacts.manifest(run_id, with_hashes=hashes)


@router.get("/runs/{run_id}/table/{path:path}", response_model=TableResponse, summary="CSV artifact as a JSON table")
def get_table(
    run_id: RunIdPath,
    path: str,
    container: Container = Depends(get_container),
    max_rows: Annotated[int, Query(ge=1, le=50_000)] = 20_000,
) -> TableResponse:
    return container.artifacts.table(run_id, path, max_rows=max_rows)


@router.get(
    "/runs/{run_id}/artifacts/{path:path}",
    summary="Download one artifact (read-only, allowlisted types)",
    response_class=StreamingResponse,
    responses={200: {"content": {"application/octet-stream": {}}, "description": "Artifact bytes"}},
)
def download_artifact(run_id: RunIdPath, path: str, container: Container = Depends(get_container)) -> StreamingResponse:
    artifact = container.artifacts.resolve(run_id, path)
    filename = artifact.relative.rsplit("/", 1)[-1]
    disposition = "inline" if artifact.media_type in INLINE_TYPES else "attachment"
    headers = {
        "Content-Disposition": f"{disposition}; filename*=UTF-8''{quote(filename)}",
        "Content-Length": str(artifact.size_bytes),
        "Content-Security-Policy": "default-src 'none'; sandbox",
    }
    return StreamingResponse(container.store.iter_artifact(artifact), media_type=artifact.media_type, headers=headers)
