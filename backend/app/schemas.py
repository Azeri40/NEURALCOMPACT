"""Pydantic v2 API schemas: the typed contract shared by backend and frontend.

Rules that apply to every scientific value:
* a missing value is ``None`` with an explicit ``status``; it is never replaced by 0;
* every value read from an artifact carries a :class:`Provenance` (run_id, artifact
  path, artifact SHA-256, key inside the artifact).
"""

from __future__ import annotations

import math
import re
from datetime import datetime
from enum import Enum
from typing import Annotated, Any, Generic, Literal, TypeVar

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
)

# ---------------------------------------------------------------------------
# Identifiers
# ---------------------------------------------------------------------------
RUN_ID_PATTERN = r"^[A-Za-z0-9_][A-Za-z0-9_.\-]{0,127}$"
TEMPLATE_ID_PATTERN = r"^[a-z0-9][a-z0-9_]{0,63}$"
JOB_ID_PATTERN = r"^[0-9]{1,12}(_[0-9]{1,6})?$"
SESSION_ID_PATTERN = r"^[A-Za-z0-9_\-]{1,64}$"
TOOL_NAME_PATTERN = r"^[A-Za-z_][A-Za-z0-9_]{0,63}$"
MODEL_NAME_PATTERN = r"^[a-z0-9][a-z0-9_]{0,39}$"

_CONTROL_CHARS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def _check_run_id(value: str) -> str:
    if ".." in value:
        raise ValueError("run_id must not contain '..'")
    return value


RunId = Annotated[str, StringConstraints(pattern=RUN_ID_PATTERN), AfterValidator(_check_run_id)]
TemplateId = Annotated[str, StringConstraints(pattern=TEMPLATE_ID_PATTERN)]
JobId = Annotated[str, StringConstraints(pattern=JOB_ID_PATTERN)]
SessionId = Annotated[str, StringConstraints(pattern=SESSION_ID_PATTERN)]
ModelName = Annotated[str, StringConstraints(pattern=MODEL_NAME_PATTERN)]


def is_valid_run_id(value: str) -> bool:
    return bool(re.fullmatch(RUN_ID_PATTERN, value)) and ".." not in value


def finite_or_none(value: Any) -> float | None:
    """Convert to float; NaN/inf/non-numeric become ``None`` (never 0)."""
    if isinstance(value, bool) or value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


# ---------------------------------------------------------------------------
# Status enums
# ---------------------------------------------------------------------------
class RunStatus(str, Enum):
    pending = "pending"
    queued = "queued"
    running = "running"
    completed = "completed"
    failed = "failed"
    cancelled = "cancelled"
    timeout = "timeout"
    out_of_memory = "out_of_memory"
    unknown = "unknown"


JobState = RunStatus  # identical vocabulary for jobs and runs
ACTIVE_STATES = frozenset({RunStatus.pending, RunStatus.queued, RunStatus.running})
TERMINAL_STATES = frozenset(
    {RunStatus.completed, RunStatus.failed, RunStatus.cancelled, RunStatus.timeout, RunStatus.out_of_memory}
)

ValueStatus = Literal["available", "not_available", "not_applicable"]
CheckStatus = Literal["pass", "fail", "not_available", "not_applicable"]


# ---------------------------------------------------------------------------
# Provenance and values
# ---------------------------------------------------------------------------
class Provenance(BaseModel):
    run_id: str
    artifact: str = Field(description="Path of the source artifact, relative to the run directory")
    sha256: str | None = Field(None, description="SHA-256 of the artifact bytes that were read")
    key: str | None = Field(None, description="Location of the value inside the artifact")
    recorded_at: datetime | None = None
    fixture: bool = Field(False, description="True when the run is a labelled development/test fixture")


class MetricValue(BaseModel):
    name: str
    label: str
    value: float | None = None
    unit: str | None = None
    status: ValueStatus = "not_available"
    reference_value: float | None = None
    reference_model: str | None = None
    abs_error: float | None = None
    rel_error: float | None = Field(None, description="Relative error as a fraction (not percent)")
    provenance: Provenance | None = None


# ---------------------------------------------------------------------------
# Generic responses
# ---------------------------------------------------------------------------
class ErrorBody(BaseModel):
    code: str
    message: str
    request_id: str | None = None
    details: dict[str, Any] = Field(default_factory=dict)


class ErrorResponse(BaseModel):
    error: ErrorBody


T = TypeVar("T")


class PaginatedResponse(BaseModel, Generic[T]):
    items: list[T]
    total: int
    limit: int
    offset: int


ComponentState = Literal["ok", "disabled", "unavailable", "error"]


class ComponentStatus(BaseModel):
    status: ComponentState
    detail: str | None = None


class HealthResponse(BaseModel):
    status: Literal["ok"] = "ok"
    service: str = "compactai-backend"
    version: str
    mode: str


class ReadyResponse(BaseModel):
    status: Literal["ready", "degraded"]
    version: str
    mode: str
    components: dict[str, ComponentStatus]


class CapabilitiesResponse(BaseModel):
    version: str
    mode: str
    agent_mode: str
    agent_available: bool
    gateway_available: bool
    cancellation_supported: bool
    structured_submission_supported: bool
    shared_experiment_config: bool
    shared_evaluation_schemas: bool
    auth_required: bool
    poll_interval_s: float = 5.0


# ---------------------------------------------------------------------------
# Runs and artifacts
# ---------------------------------------------------------------------------
class ArtifactInfo(BaseModel):
    path: str
    kind: str
    media_type: str
    size_bytes: int
    modified_at: datetime | None = None
    sha256: str | None = None
    downloadable: bool = True


class ArtifactManifest(BaseModel):
    run_id: str
    artifacts: list[ArtifactInfo]
    expected_present: dict[str, bool] = Field(
        default_factory=dict, description="Official run layout entries and whether each exists"
    )
    missing: list[str] = Field(default_factory=list)
    complete: bool = False
    generated_at: datetime


class RunSummary(BaseModel):
    run_id: str
    template: str | None = None
    model: str | None = None
    status: RunStatus = RunStatus.unknown
    status_source: str = Field("inferred", description="meta.json, jobs.db, or inferred from artifacts")
    created_at: datetime | None = None
    started_at: datetime | None = None
    ended_at: datetime | None = None
    duration_s: float | None = None
    seed: int | None = None
    slurm_job_id: str | None = None
    owner: str | None = None
    dataset_hash: str | None = None
    git_sha: str | None = None
    availability: dict[str, bool] = Field(default_factory=dict)
    is_fixture: bool = False


class RunDetail(RunSummary):
    meta: dict[str, Any] = Field(default_factory=dict)
    meta_error: str | None = None
    config: dict[str, Any] | None = None
    config_error: str | None = None
    config_source: str | None = Field(None, description="Artifact the config was read from (config.yaml or run.json)")
    artifact_count: int = 0
    notes_available: bool = False


class ConfigResponse(BaseModel):
    run_id: str
    available: bool
    config: dict[str, Any] | None = None
    error: str | None = None
    provenance: Provenance | None = None


class LossPoint(BaseModel):
    epoch: int
    train_loss: float | None = None
    val_loss: float | None = None
    lr: float | None = None
    time_s: float | None = None


class LossResponse(BaseModel):
    run_id: str
    available: bool
    points: list[LossPoint] = Field(default_factory=list)
    current_epoch: int | None = None
    total_epochs: int | None = Field(None, description="From config.yaml 'epochs'; None if unknown")
    progress: float | None = Field(None, description="current/total in [0,1]; None when either is unknown")
    truncated: bool = False
    skipped_lines: int = 0
    provenance: Provenance | None = None


class PhysicsCheckRow(BaseModel):
    name: str
    label: str
    value: float | None = None
    tolerance: float | None = None
    unit: str | None = None
    status: CheckStatus = "not_available"
    explanation: str | None = None
    provenance: Provenance | None = None


class PhysicsResponse(BaseModel):
    run_id: str
    available: bool
    overall_status: CheckStatus = "not_available"
    checks: list[PhysicsCheckRow] = Field(default_factory=list)
    provenance: Provenance | None = None
    error: str | None = None


class BenchmarkResponse(BaseModel):
    run_id: str
    available: bool
    device_family: str | None = None
    reference_model: str | None = None
    dataset_hash: str | None = None
    eval_protocol: str | None = None
    accuracy: list[MetricValue] = Field(default_factory=list)
    figures_of_merit: list[MetricValue] = Field(default_factory=list)
    performance: list[MetricValue] = Field(default_factory=list)
    provenance: Provenance | None = None
    error: str | None = None


class SpiceRow(BaseModel):
    circuit: str
    model: str
    convergence_rate: float | None = Field(None, description="Fraction of successful scenarios, 0..1")
    median_runtime_s: float | None = None
    iqr_runtime_s: float | None = None
    newton_iterations: float | None = None
    n_repeats: int | None = None
    n_scenarios: int | None = None
    provenance: Provenance | None = None


class SimulationResponse(BaseModel):
    run_id: str
    export_available: bool
    export: list[MetricValue] = Field(default_factory=list)
    export_details: dict[str, Any] = Field(default_factory=dict)
    export_provenance: Provenance | None = None
    spice_available: bool
    spice_rows: list[SpiceRow] = Field(default_factory=list)
    spice_provenance: Provenance | None = None
    verilog_a_path: str | None = None
    curve_artifacts: list[str] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)


class MetricsResponse(BaseModel):
    """``get_metrics``: benchmark.json + physics_report.json merged (PDF §8.2)."""

    run_id: str
    benchmark: BenchmarkResponse
    physics: PhysicsResponse


class TableResponse(BaseModel):
    run_id: str
    artifact: str
    columns: list[str]
    rows: list[list[float | str | None]]
    truncated: bool = False
    provenance: Provenance


# ---------------------------------------------------------------------------
# Templates
# ---------------------------------------------------------------------------
class TemplateSummary(BaseModel):
    template_id: str
    device: str | None = None
    name: str | None = None
    status: Literal["available", "incomplete", "invalid"] = "incomplete"
    description: str | None = None
    inputs: list[str] = Field(default_factory=list)
    outputs: list[str] = Field(default_factory=list)
    constraints: list[str] = Field(default_factory=list)
    supported_models: list[str] = Field(default_factory=list)
    data_sources: list[str] = Field(default_factory=list)
    has_card: bool = False
    error: str | None = None


class TemplateDetail(TemplateSummary):
    data_source: Any = None
    sweep: Any = None
    figures_of_merit: list[str] = Field(default_factory=list)
    capabilities: list[str] = Field(default_factory=list)
    raw: dict[str, Any] = Field(default_factory=dict)
    card_markdown: str | None = None


# ---------------------------------------------------------------------------
# Jobs
# ---------------------------------------------------------------------------
class JobSummary(BaseModel):
    job_id: str
    run_id: str | None = None
    state: RunStatus = RunStatus.unknown
    raw_state: str | None = None
    job_name: str | None = None
    owner: str | None = None
    gpu_slice: str | None = None
    submitted_at: datetime | None = None
    started_at: datetime | None = None
    ended_at: datetime | None = None
    duration_s: float | None = None
    reason: str | None = None
    reason_explanation: str | None = None
    is_active: bool = False


class TrainingProgress(BaseModel):
    current_epoch: int | None = None
    total_epochs: int | None = None
    fraction: float | None = None
    last_train_loss: float | None = None
    last_val_loss: float | None = None


class JobDetail(JobSummary):
    requested_resources: dict[str, Any] = Field(default_factory=dict)
    progress: TrainingProgress | None = None
    log_tail: list[str] | None = None
    cancellable: bool = False
    cancel_blocked_reason: str | None = None


class BudgetStatus(BaseModel):
    available: bool
    remaining_minutes: float | None = None
    used_minutes: float | None = None
    open_jobs: int | None = None
    max_open_jobs: int | None = None
    source: str | None = None
    message: str | None = None


class CancelRequest(StrictModel):
    reason: Annotated[str, StringConstraints(min_length=3, max_length=200, strip_whitespace=True)]
    job_id: JobId | None = None

    @field_validator("reason")
    @classmethod
    def _plain_text(cls, value: str) -> str:
        if _CONTROL_CHARS.search(value):
            raise ValueError("reason contains control characters")
        return value


class CancelResponse(BaseModel):
    run_id: str
    job_id: str
    cancelled: bool
    message: str


# ---------------------------------------------------------------------------
# Chat / agent
# ---------------------------------------------------------------------------
class ChatMessage(StrictModel):
    role: Literal["user", "assistant"]
    content: Annotated[str, StringConstraints(max_length=8000)]


class ChatRequest(StrictModel):
    question: Annotated[str, StringConstraints(min_length=1, max_length=4000, strip_whitespace=True)]
    session_id: SessionId = "default"
    history: list[ChatMessage] = Field(default_factory=list, max_length=20)
    client_request_id: Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_\-]{8,64}$")] | None = Field(
        None, description="Idempotency key: retries with the same key never create a second agent request"
    )

    @field_validator("question")
    @classmethod
    def _no_control_chars(cls, value: str) -> str:
        if _CONTROL_CHARS.search(value):
            raise ValueError("question contains control characters")
        if not value:
            raise ValueError("question must not be empty")
        return value


class ToolTraceItem(BaseModel):
    step: int
    tool: str
    arguments: dict[str, Any] = Field(default_factory=dict)
    status: Literal["ok", "error", "rejected", "unknown"] = "unknown"
    output_summary: str | None = None
    observation: Any = None
    run_ids: list[str] = Field(default_factory=list)
    job_ids: list[str] = Field(default_factory=list)
    started_at: datetime | None = None
    duration_ms: float | None = None
    error: str | None = None


class SourceRef(BaseModel):
    run_id: str
    artifact: str | None = None
    label: str | None = None


class ResultCard(BaseModel):
    """Deterministic result card rendered from run artifacts, never from LLM text."""

    run_id: str
    title: str
    status: RunStatus
    is_fixture: bool = False
    metrics: list[MetricValue] = Field(default_factory=list)
    physics_overall: CheckStatus = "not_available"


class GroundingReport(BaseModel):
    numbers_in_answer: int = 0
    grounded: list[str] = Field(default_factory=list)
    ungrounded: list[str] = Field(default_factory=list)
    agent_reported_check: list[str] | None = Field(
        None, description="Ungrounded numbers reported by the agent's own grounding_check, if provided"
    )


AnswerTrust = Literal["no_numbers", "grounded", "contains_unverified_numbers", "no_answer"]


class ChatResponse(BaseModel):
    request_id: str
    session_id: str
    status: Literal["completed", "pending", "error"]
    answer: str | None = None
    answer_trust: AnswerTrust = "no_answer"
    tool_trace: list[ToolTraceItem] = Field(default_factory=list)
    run_ids: list[str] = Field(default_factory=list)
    job_ids: list[str] = Field(default_factory=list)
    sources: list[SourceRef] = Field(default_factory=list)
    result_cards: list[ResultCard] = Field(default_factory=list)
    grounding: GroundingReport = Field(default_factory=GroundingReport)
    agent_mode: str
    development_fixture: bool = False
    error: str | None = None
    created_at: datetime


# ---------------------------------------------------------------------------
# Comparison
# ---------------------------------------------------------------------------
class ComparisonRequest(StrictModel):
    run_ids: list[RunId] = Field(min_length=2, max_length=8)

    @field_validator("run_ids")
    @classmethod
    def _unique(cls, value: list[str]) -> list[str]:
        if len(set(value)) != len(value):
            raise ValueError("run_ids must be unique")
        return value


class ComparisonRow(BaseModel):
    metric: str
    label: str
    unit: str | None = None
    group: Literal["accuracy", "figures_of_merit", "performance", "physics", "spice"]
    values: dict[str, MetricValue]


class ComparisonResponse(BaseModel):
    runs: list[RunSummary]
    rows: list[ComparisonRow]
    comparable: bool
    warnings: list[str] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Replay
# ---------------------------------------------------------------------------
ReplayKind = Literal["config", "agent_tool", "agent_answer", "training", "physics", "benchmark", "export", "spice", "note"]


class ReplayEvent(BaseModel):
    index: int
    kind: ReplayKind
    title: str
    timestamp: datetime | None = Field(None, description="Recorded time, or None if the artifact has none")
    payload: dict[str, Any] = Field(default_factory=dict)
    source_artifact: str | None = None


class ReplayResponse(BaseModel):
    label: str = "REPLAY — Previously completed experiment."
    run_id: str
    run: RunSummary
    original_started_at: datetime | None = None
    original_ended_at: datetime | None = None
    tool_trace_available: bool
    training_log_available: bool
    events: list[ReplayEvent]
    notices: list[str] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Structured experiment submission (official fallback workflow)
# ---------------------------------------------------------------------------
class ExperimentValidateRequest(StrictModel):
    config: dict[str, Any]


class ExperimentValidateResponse(BaseModel):
    valid: bool
    errors: list[str] = Field(default_factory=list)
    normalized_config: dict[str, Any] | None = None
    validation_token: str | None = None
    schema_source: Literal["shared", "compat"]


class ExperimentSubmitRequest(StrictModel):
    normalized_config: dict[str, Any]
    validation_token: Annotated[str, StringConstraints(pattern=r"^val-[0-9a-f]{16}$")]
    confirm_gpu_submission: bool = Field(
        False, description="Must be true: an explicit user authorisation to spend GPU budget"
    )


class ExperimentSubmitResponse(BaseModel):
    job_id: str
    run_id: str | None = None
    message: str
