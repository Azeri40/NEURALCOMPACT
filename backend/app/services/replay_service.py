"""Offline replay of a completed run (PDF §8.2 step 7, §19 fallback demo).

Replay only re-reads recorded artifacts. It never contacts the agent, never
submits a job and never invents an event: if the run has no recorded agent tool
trace, the response says so explicitly.
"""

from __future__ import annotations

from typing import Any

from ..exceptions import (
    ArtifactNotFoundError,
    ArtifactTooLargeError,
    ConflictError,
    CorruptArtifactError,
)
from ..schemas import ReplayEvent, ReplayResponse, RunStatus
from ..security import redact_obj
from ..storage import parse_datetime
from .metrics_service import MetricsService
from .run_service import RunService

TRACE_FILES = ("agent_trace.jsonl", "agent_trace.json")
MAX_TRAINING_EVENTS = 20
MAX_TRACE_EVENTS = 50



def _src(provenance, default: str) -> str:
    """The artifact an event was read from (run.json for team pipeline runs)."""
    return provenance.artifact if provenance is not None else default

class ReplayService:
    def __init__(self, runs: RunService, metrics: MetricsService) -> None:
        self.runs = runs
        self.metrics = metrics

    def _trace(self, run_id: str) -> tuple[list[dict[str, Any]], str | None, list[str]]:
        store = self.runs.store
        notices: list[str] = []
        for name in TRACE_FILES:
            try:
                if name.endswith(".jsonl"):
                    records, _, truncated, skipped = store.read_jsonl(run_id, name)
                    if skipped:
                        notices.append(f"{skipped} unreadable line(s) in {name} were skipped.")
                    if truncated:
                        notices.append(f"{name} is large; only its most recent part is replayed.")
                    return records, name, notices
                data, _ = store.read_json(run_id, name)
                items = data.get("steps") if isinstance(data, dict) else data
                if isinstance(items, list):
                    return [i for i in items if isinstance(i, dict)], name, notices
                notices.append(f"{name} has an unexpected format and was not replayed.")
            except ArtifactNotFoundError:
                continue
            except (CorruptArtifactError, ArtifactTooLargeError) as exc:
                notices.append(exc.message)
        return [], None, notices

    def replay(self, run_id: str) -> ReplayResponse:
        summary = self.runs.store.get_run(run_id)
        if summary.status != RunStatus.completed:
            raise ConflictError(
                f"Replay is available only for completed runs; this run is '{summary.status.value}'."
            )
        events: list[ReplayEvent] = []
        notices: list[str] = []

        def add(kind, title, payload=None, timestamp=None, source=None) -> None:
            events.append(
                ReplayEvent(index=len(events), kind=kind, title=title, timestamp=timestamp, payload=payload or {}, source_artifact=source)
            )

        config = self.runs.config(run_id)
        if config.available:
            add("config", "Validated ExperimentConfig recorded", {"config": config.config}, summary.created_at, _src(config.provenance, "config.yaml"))
        else:
            notices.append("config.yaml is not available for this run.")

        trace, trace_file, trace_notices = self._trace(run_id)
        notices.extend(trace_notices)
        if trace_file is None:
            notices.append("No recorded agent tool trace exists for this run; agent steps cannot be replayed.")
        for record in trace[:MAX_TRACE_EVENTS]:
            record = redact_obj(record)
            is_answer = record.get("type") == "answer" or "answer" in record and "tool" not in record
            title = "Agent answer (recorded)" if is_answer else f"Tool call: {str(record.get('tool', '?'))[:64]}"
            add(
                "agent_answer" if is_answer else "agent_tool",
                title,
                record,
                parse_datetime(record.get("timestamp") or record.get("started_at")),
                trace_file,
            )

        loss = self.runs.loss(run_id)
        if loss.available:
            stride = max(1, -(-len(loss.points) // MAX_TRAINING_EVENTS))
            sampled = loss.points[::stride]
            if sampled[-1] is not loss.points[-1]:
                sampled.append(loss.points[-1])
            for point in sampled:
                add("training", f"Epoch {point.epoch}", point.model_dump(), None, _src(loss.provenance, "metrics.jsonl"))
        else:
            notices.append("No recorded training log (metrics.jsonl) for this run.")

        physics = self.metrics.physics(run_id)
        if physics.available:
            add(
                "physics",
                f"Physics validation: {physics.overall_status.upper()}",
                {"checks": [c.model_dump(mode="json") for c in physics.checks]},
                None,
                _src(physics.provenance, "physics_report.json"),
            )
        bench = self.metrics.benchmark(run_id)
        if bench.available:
            add(
                "benchmark",
                "Benchmark report recorded",
                {
                    "accuracy": [m.model_dump(mode="json") for m in bench.accuracy if m.status == "available"],
                    "figures_of_merit": [m.model_dump(mode="json") for m in bench.figures_of_merit if m.status == "available"],
                },
                None,
                _src(bench.provenance, "benchmark.json"),
            )
        sim = self.metrics.simulation(run_id)
        if sim.export_available:
            add("export", "Verilog-A export report recorded", {"export": [m.model_dump(mode="json") for m in sim.export], **sim.export_details}, None, "export/export_report.json")
        if sim.spice_available:
            add("spice", "SPICE benchmark recorded", {"rows": [r.model_dump(mode="json") for r in sim.spice_rows]}, None, _src(sim.spice_provenance, "spice/spice_report.json"))
        if summary.ended_at:
            add("note", "Run finished", {"ended_at": summary.ended_at.isoformat()}, summary.ended_at, "meta.json")

        return ReplayResponse(
            run_id=run_id,
            run=summary,
            original_started_at=summary.started_at or summary.created_at,
            original_ended_at=summary.ended_at,
            tool_trace_available=trace_file is not None,
            training_log_available=loss.available,
            events=events,
            notices=notices,
        )
