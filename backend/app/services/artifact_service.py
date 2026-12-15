"""Artifact manifests, safe downloads and CSV tables."""

from __future__ import annotations

from ..schemas import ArtifactManifest, TableResponse
from ..storage import ResolvedArtifact, RunStore


class ArtifactService:
    def __init__(self, store: RunStore) -> None:
        self.store = store

    def manifest(self, run_id: str, *, with_hashes: bool = False) -> ArtifactManifest:
        return self.store.manifest(run_id, with_hashes=with_hashes)

    def resolve(self, run_id: str, path: str) -> ResolvedArtifact:
        return self.store.resolve_artifact(run_id, path)

    def table(self, run_id: str, path: str, *, max_rows: int = 20_000) -> TableResponse:
        columns, rows, provenance, truncated = self.store.read_csv(run_id, path, max_rows=max_rows)
        return TableResponse(
            run_id=run_id, artifact=provenance.artifact, columns=columns, rows=rows,
            truncated=truncated, provenance=provenance,
        )
