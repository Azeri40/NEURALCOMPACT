"""Experiment listing, run detail, configuration and training-loss views."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, Literal

from ..exceptions import ArtifactNotFoundError, ArtifactTooLargeError, CorruptArtifactError
from ..schemas import (
    ConfigResponse,
    LossPoint,
    LossResponse,
    PaginatedResponse,
    RunDetail,
    RunSummary,
    finite_or_none,
)
from ..security import redact_obj
from ..storage import RunStore

SortKey = Literal["created_at", "run_id", "template", "model", "status", "duration_s"]
_EPOCH = datetime.min.replace(tzinfo=UTC)


class RunService:
    def __init__(self, store: RunStore, job_status_lookup=None) -> None:
        """``job_status_lookup(run_id) -> JobSummary | None`` overlays live gateway state."""
        self.store = store
        self.job_status_lookup = job_status_lookup

    def _overlay_job_state(self, summary: RunSummary) -> RunSummary:
        """For runs without a recorded final status, show the gateway's live job state."""
        if self.job_status_lookup is None or summary.status_source == "meta.json" and summary.status.value in {
            "completed", "failed", "cancelled", "timeout", "out_of_memory"
        }:
            return summary
        job = self.job_status_lookup(summary.run_id)
        if job is not None:
            summary.status = job.state
            summary.status_source = "jobs.db"
            summary.slurm_job_id = summary.slurm_job_id or job.job_id
        return summary

    def list_runs(
        self,
        *,
        filters: dict[str, Any],
        sort: SortKey = "created_at",
        descending: bool = True,
        limit: int = 50,
        offset: int = 0,
    ) -> PaginatedResponse[RunSummary]:
        runs = [self._overlay_job_state(r) for r in self.store.list_runs(None)]
        runs = [r for r in runs if self.store.matches(r, filters)] if filters else runs

        def key(run: RunSummary):
            value = getattr(run, sort)
            if sort == "created_at":
                return run.started_at or run.created_at or _EPOCH
            if sort == "status":
                return run.status.value
            if value is None:
                return "" if sort != "duration_s" else -1.0
            return value

        runs.sort(key=key, reverse=descending)
        return PaginatedResponse[RunSummary](
            items=runs[offset : offset + limit], total=len(runs), limit=limit, offset=offset
        )

    def detail(self, run_id: str) -> RunDetail:
        summary = self._overlay_job_state(self.store.get_run(run_id))
        meta, meta_error = self.store.read_meta(run_id, missing_ok=True, errors_ok=True)
        config, config_error = self.store.read_config(run_id, missing_ok=True, errors_ok=True)
        artifacts = self.store.list_artifacts(run_id)
        return RunDetail(
            **summary.model_dump(),
            meta=redact_obj(meta) if meta else {},
            meta_error=meta_error,
            config=redact_obj(config) if config else None,
            config_error=config_error,
            config_source=("config.yaml" if self.store.read_artifact_exists(run_id, "config.yaml") else "run.json") if config else None,
            artifact_count=len(artifacts),
            notes_available=any(a.path == "notes.md" for a in artifacts),
        )

    def config(self, run_id: str) -> ConfigResponse:
        self.store.run_dir(run_id)
        try:
            data, provenance = self.store.read_yaml(run_id, "config.yaml")
        except ArtifactNotFoundError:
            record, record_prov = self.store.read_run_record(run_id)
            if record is not None and record_prov is not None and isinstance(record.get("config"), dict):
                return ConfigResponse(
                    run_id=run_id, available=True, config=redact_obj(record["config"]),
                    provenance=record_prov.model_copy(update={"key": "config"}),
                )
            return ConfigResponse(run_id=run_id, available=False)
        except (CorruptArtifactError, ArtifactTooLargeError) as exc:
            return ConfigResponse(run_id=run_id, available=False, error=exc.message)
        if not isinstance(data, dict):
            return ConfigResponse(run_id=run_id, available=False, error="config.yaml is not a mapping.")
        return ConfigResponse(run_id=run_id, available=True, config=redact_obj(data), provenance=provenance)

    def loss(self, run_id: str, *, max_points: int = 5000) -> LossResponse:
        """Training/validation loss from metrics.jsonl (epoch-level records).

        Progress is reported only when both the current epoch (last record) and the
        configured total (config.yaml ``epochs``) are known; otherwise ``None``.
        """
        self.store.run_dir(run_id)
        config, _ = self.store.read_config(run_id, missing_ok=True, errors_ok=True)
        config = config or {}
        total = config.get("epochs")
        if total is None and isinstance(config.get("training"), dict):
            total = config["training"].get("epochs")  # team run.json config layout
        total_epochs = total if isinstance(total, int) and not isinstance(total, bool) and total > 0 else None
        zero_based = False
        try:
            records, provenance, truncated, skipped = self.store.read_jsonl(run_id, "metrics.jsonl")
        except ArtifactNotFoundError:
            # Team pipeline: run.json -> training.history = [{epoch, train_loss, val_latent_mse}]
            record, record_prov = self.store.read_run_record(run_id)
            training = record.get("training") if record and isinstance(record.get("training"), dict) else {}
            history = training.get("history")
            if not isinstance(history, list) or record_prov is None:
                return LossResponse(run_id=run_id, available=False, total_epochs=total_epochs)
            records = [
                {**item, "val_loss": item.get("val_loss", item.get("val_latent_mse"))}
                for item in history
                if isinstance(item, dict)
            ]
            provenance = record_prov.model_copy(update={"key": "training.history"})
            truncated, skipped = False, len(history) - len(records)
            zero_based = True  # neuralcompact/training/trainer.py logs range(epochs) indices

        points: list[LossPoint] = []
        for record in records:
            epoch = record.get("epoch", record.get("step"))
            if not isinstance(epoch, int) or isinstance(epoch, bool):
                skipped += 1
                continue
            points.append(
                LossPoint(
                    epoch=epoch,
                    train_loss=finite_or_none(record.get("train_loss", record.get("loss"))),
                    val_loss=finite_or_none(record.get("val_loss")),
                    lr=finite_or_none(record.get("lr")),
                    time_s=finite_or_none(record.get("time_s", record.get("elapsed_s"))),
                )
            )
        if len(points) > max_points:
            stride = -(-len(points) // max_points)
            last = points[-1]
            points = points[::stride]
            if points[-1] is not last:
                points.append(last)
            truncated = True
        current = points[-1].epoch if points else None
        progress = None
        if current is not None and total_epochs:
            # Contract: "epoch" is the 1-based number of completed epochs.
            done = current + 1 if zero_based else current
            progress = min(max(done / total_epochs, 0.0), 1.0)
        return LossResponse(
            run_id=run_id,
            available=bool(points),
            points=points,
            current_epoch=current,
            total_epochs=total_epochs,
            progress=progress,
            truncated=truncated,
            skipped_lines=skipped,
            provenance=provenance,
        )
