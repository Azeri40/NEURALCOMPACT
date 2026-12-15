"""Side-by-side comparison of runs, with scientific-fairness warnings.

The service never ranks models. It aligns recorded values and warns when runs
differ in dataset, evaluation protocol, device template or reference model.
"""

from __future__ import annotations

from ..schemas import (
    ComparisonResponse,
    ComparisonRow,
    MetricValue,
    Provenance,
    RunStatus,
    RunSummary,
)
from .metrics_service import MetricsService


class ComparisonService:
    def __init__(self, metrics: MetricsService) -> None:
        self.metrics = metrics

    def compare(self, run_ids: list[str]) -> ComparisonResponse:
        store = self.metrics.store
        summaries: list[RunSummary] = [store.get_run(run_id) for run_id in run_ids]
        rows: dict[str, ComparisonRow] = {}
        protocols: dict[str, str | None] = {}
        datasets: dict[str, str | None] = {}
        references: dict[str, str | None] = {}

        def put(group, metric: MetricValue, run_id: str, key: str | None = None) -> None:
            row_key = key or f"{group}.{metric.name}"
            row = rows.get(row_key)
            if row is None:
                row = rows[row_key] = ComparisonRow(
                    metric=metric.name, label=metric.label, unit=metric.unit, group=group, values={}
                )
            row.values[run_id] = metric

        for summary in summaries:
            run_id = summary.run_id
            bench = self.metrics.benchmark(run_id)
            physics = self.metrics.physics(run_id)
            sim = self.metrics.simulation(run_id)
            protocols[run_id] = bench.eval_protocol
            datasets[run_id] = bench.dataset_hash or summary.dataset_hash
            references[run_id] = bench.reference_model
            for metric in bench.accuracy:
                put("accuracy", metric, run_id)
            for metric in bench.figures_of_merit:
                put("figures_of_merit", metric, run_id)
            for metric in bench.performance:
                put("performance", metric, run_id)
            put(
                "performance",
                MetricValue(
                    name="training_duration_s", label="Training duration (meta.json)", unit="s",
                    value=summary.duration_s,
                    status="available" if summary.duration_s is not None else "not_available",
                    provenance=Provenance(run_id=run_id, artifact="meta.json", key="start/end", fixture=summary.is_fixture)
                    if summary.duration_s is not None else None,
                ),
                run_id,
            )
            for check in physics.checks:
                put(
                    "physics",
                    MetricValue(
                        name=check.name, label=f"{check.label} ({check.status})", unit=check.unit, value=check.value,
                        status="available" if check.value is not None else ("not_applicable" if check.status == "not_applicable" else "not_available"),
                        provenance=check.provenance,
                    ),
                    run_id,
                    key=f"physics.{check.name}",
                )
            for spice in sim.spice_rows:
                for field, label, unit in (
                    ("convergence_rate", "convergence", "fraction"),
                    ("median_runtime_s", "median runtime", "s"),
                ):
                    value = getattr(spice, field)
                    put(
                        "spice",
                        MetricValue(
                            name=f"{spice.circuit}.{spice.model}.{field}",
                            label=f"{spice.circuit} / {spice.model}: {label}", unit=unit, value=value,
                            status="available" if value is not None else "not_available",
                            provenance=spice.provenance,
                        ),
                        run_id,
                    )

        # Fill gaps so every row has an explicit entry per run.
        for row in rows.values():
            for summary in summaries:
                row.values.setdefault(
                    summary.run_id, MetricValue(name=row.metric, label=row.label, unit=row.unit, status="not_available")
                )

        warnings, comparable = self._fairness(summaries, datasets, protocols, references)
        return ComparisonResponse(runs=summaries, rows=list(rows.values()), comparable=comparable, warnings=warnings)

    @staticmethod
    def _fairness(summaries, datasets, protocols, references) -> tuple[list[str], bool]:
        warnings: list[str] = []
        comparable = True
        missing_ds = [r for r, h in datasets.items() if not h]
        known_ds = {h for h in datasets.values() if h}
        if len(known_ds) > 1:
            comparable = False
            warnings.append("Runs use different datasets (dataset_hash differs) — the comparison may not be scientifically fair.")
        if missing_ds:
            warnings.append(f"Dataset hash not recorded for: {', '.join(missing_ds)} — dataset equality cannot be verified.")
        known_protocols = {p for p in protocols.values() if p}
        if len(known_protocols) > 1:
            comparable = False
            warnings.append(f"Evaluation protocols differ ({', '.join(sorted(known_protocols))}) — metrics are not directly comparable.")
        if any(p is None for p in protocols.values()):
            warnings.append("Evaluation protocol is not recorded for some runs; protocol compatibility cannot be verified.")
        templates = {s.template for s in summaries}
        if len(templates) > 1:
            comparable = False
            warnings.append("Runs belong to different device templates — device-specific metrics are not comparable.")
        known_refs = {r for r in references.values() if r}
        if len(known_refs) > 1:
            comparable = False
            warnings.append("Runs were evaluated against different reference models.")
        if any(s.is_fixture for s in summaries):
            warnings.append("Includes DEVELOPMENT / TEST FIXTURE runs — not research results.")
        unfinished = [s.run_id for s in summaries if s.status != RunStatus.completed]
        if unfinished:
            warnings.append(f"Not completed: {', '.join(unfinished)} — values may be partial.")
        return warnings, comparable
