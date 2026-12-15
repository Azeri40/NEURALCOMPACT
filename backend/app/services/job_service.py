"""Job status, progress and authorised cancellation (via the approved Gateway only)."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from ..adapters.job_gateway import GatewayAdapter, JobsDbReader, JobsDbUnavailable
from ..exceptions import (
    ConflictError,
    GatewayUnavailableError,
    InvalidInputError,
    NotFoundError,
    PermissionDeniedError,
)
from ..schemas import (
    ACTIVE_STATES,
    BudgetStatus,
    CancelRequest,
    CancelResponse,
    JobDetail,
    JobSummary,
    PaginatedResponse,
    RunStatus,
    TrainingProgress,
    finite_or_none,
)
from ..security import redact_text
from ..storage import normalize_status, parse_datetime
from .run_service import RunService

# squeue reasons (PDF §10.8) with plain-language explanations.
REASON_EXPLANATIONS = {
    "resources": "All GPU slices are busy. The job will start when one frees up.",
    "priority": "Other jobs are ahead in the fair-share queue.",
    "assocgrpgres": "The team's slice of this type is already in use (one fast and one debug slice per team).",
    "minutes": "The remaining GPU budget does not cover the requested --time. Reduce --time or check the ledger.",
    "qos": "The team has reached the submitted-job limit (8 per team).",
}
_GATEWAY_PENDING = {"submitted", "inbox", "validated", "accepted", "pending_submit"}


def explain_reason(reason: str | None) -> str | None:
    if not reason:
        return None
    lowered = reason.lower()
    for key, text in REASON_EXPLANATIONS.items():
        if key in lowered:
            return text
    return None


def _job_state(raw: Any, has_slurm_id: bool) -> RunStatus:
    text = str(raw or "").strip().lower()
    if text in _GATEWAY_PENDING:
        return RunStatus.pending
    if text == "pending" and has_slurm_id:
        return RunStatus.queued  # Slurm PENDING = waiting in the queue
    return normalize_status(raw) or RunStatus.unknown


class JobService:
    def __init__(self, reader: JobsDbReader, gateway: GatewayAdapter, runs: RunService) -> None:
        self.reader = reader
        self.gateway = gateway
        self.runs = runs

    def _rows(self) -> list[dict[str, Any]]:
        try:
            return self.reader.rows()
        except JobsDbUnavailable:
            raise GatewayUnavailableError(
                "Job Gateway unavailable — the jobs ledger (jobs.db) is not reachable."
            ) from None

    @staticmethod
    def _summary(row: dict[str, Any]) -> JobSummary:
        job_id = str(row["job_id"])
        state = _job_state(row.get("state"), has_slurm_id=job_id.isdigit())
        submitted = parse_datetime(row.get("submitted_at"))
        started = parse_datetime(row.get("started_at"))
        ended = parse_datetime(row.get("ended_at"))
        duration = finite_or_none(row.get("elapsed_s"))
        if duration is None and started:
            end = ended or (datetime.now(UTC) if state == RunStatus.running else None)
            duration = max((end - started).total_seconds(), 0.0) if end else None
        reason = row.get("reason")
        reason = str(reason)[:200] if reason not in (None, "", "None") else None
        return JobSummary(
            job_id=job_id,
            run_id=str(row["run_id"]) if row.get("run_id") else None,
            state=state,
            raw_state=str(row.get("state")) if row.get("state") is not None else None,
            job_name=str(row["job_name"])[:100] if row.get("job_name") else None,
            owner=str(row["owner"])[:50] if row.get("owner") else None,
            gpu_slice=str(row["gpu_slice"])[:50] if row.get("gpu_slice") else None,
            submitted_at=submitted,
            started_at=started,
            ended_at=ended,
            duration_s=duration,
            reason=reason,
            reason_explanation=explain_reason(reason),
            is_active=state in ACTIVE_STATES,
        )

    def is_available(self) -> bool:
        return self.reader.is_available()

    def list_jobs(
        self, *, state: str | None = None, run_id: str | None = None, active_only: bool = False,
        limit: int = 50, offset: int = 0,
    ) -> PaginatedResponse[JobSummary]:
        jobs = [self._summary(r) for r in self._rows()]
        if state:
            jobs = [j for j in jobs if j.state.value == state]
        if run_id:
            jobs = [j for j in jobs if j.run_id == run_id]
        if active_only:
            jobs = [j for j in jobs if j.is_active]
        return PaginatedResponse[JobSummary](items=jobs[offset : offset + limit], total=len(jobs), limit=limit, offset=offset)

    def latest_job_for_run(self, run_id: str) -> JobSummary | None:
        """Used to overlay live state on runs; never raises when the ledger is absent."""
        try:
            rows = self.reader.rows()
        except JobsDbUnavailable:
            return None
        for row in rows:
            if row.get("run_id") == run_id:
                return self._summary(row)
        return None

    def _find_row(self, job_id: str) -> dict[str, Any]:
        for row in self._rows():
            if str(row["job_id"]) == job_id:
                return row
        raise NotFoundError(f"Job '{job_id}' is not recorded in the CompactAI job ledger.")

    def _cancel_block_reason(self, job: JobSummary, requester: str) -> str | None:
        if not job.is_active:
            return f"Job is {job.state.value}; only pending, queued or running jobs can be cancelled."
        if not self.gateway.is_available():
            return "Cancellation requires the approved Job Gateway, which is not connected."
        if not self._is_owner(job, requester):
            return "Only the member who submitted this job may cancel it."
        return None

    @staticmethod
    def _is_owner(job: JobSummary, requester: str) -> bool:
        if job.owner:
            return job.owner.lower() == requester.lower()
        if job.job_name:  # Team rule R2: --job-name=<initials>-<task>
            return job.job_name.lower().startswith(f"{requester.lower()}-")
        return False  # ownership cannot be established -> deny

    def get_job(self, job_id: str, requester: str) -> JobDetail:
        row = self._find_row(job_id)
        summary = self._summary(row)
        resources = {k: row.get(k) for k in ("cpus", "mem", "time_limit", "gpu_slice", "template") if row.get(k) is not None}
        progress = None
        if summary.run_id and self.runs.store.exists(summary.run_id):
            loss = self.runs.loss(summary.run_id)
            last = loss.points[-1] if loss.points else None
            progress = TrainingProgress(
                current_epoch=loss.current_epoch,
                total_epochs=loss.total_epochs,
                fraction=loss.progress,
                last_train_loss=last.train_loss if last else None,
                last_val_loss=last.val_loss if last else None,
            )
        tail = self.gateway.log_tail(job_id)
        blocked = self._cancel_block_reason(summary, requester)
        return JobDetail(
            **summary.model_dump(),
            requested_resources=resources,
            progress=progress,
            log_tail=[redact_text(line) for line in tail] if tail else None,
            cancellable=blocked is None,
            cancel_blocked_reason=blocked,
        )

    def cancel_run(self, run_id: str, request: CancelRequest, requester: str) -> CancelResponse:
        """Cancel the active job of a run through the Gateway (never via scancel directly)."""
        candidates = [self._summary(r) for r in self._rows() if r.get("run_id") == run_id]
        if request.job_id:
            candidates = [j for j in candidates if j.job_id == request.job_id]
            if not candidates:
                raise InvalidInputError("That job does not belong to this run.")
        if not candidates:
            raise NotFoundError(f"No CompactAI job is recorded for run '{run_id}'.")
        active = [j for j in candidates if j.is_active]
        if not active:
            raise ConflictError("This run has no active job to cancel.")
        if len(active) > 1 and not request.job_id:
            raise ConflictError("This run has several active jobs; specify job_id.")
        job = active[0]
        blocked = self._cancel_block_reason(job, requester)
        if blocked:
            if not self.gateway.is_available():
                raise GatewayUnavailableError()
            raise PermissionDeniedError(blocked)
        cancelled = self.gateway.cancel(job.job_id, requester, request.reason)
        return CancelResponse(
            run_id=run_id,
            job_id=job.job_id,
            cancelled=cancelled,
            message="Cancellation requested through the Job Gateway." if cancelled else "The Job Gateway did not cancel the job.",
        )

    def budget(self) -> BudgetStatus:
        return self.gateway.budget()
