"""Normalise teammates' scientific reports into provenance-carrying API values.

This module never computes a scientific metric from model outputs. It only
*reads* values that Polad (benchmark.json), Tural (physics_report.json) and
Samur (export_report.json, spice_report.json) wrote, and attaches provenance.
The only arithmetic performed is the error between a reported prediction and a
reported reference (absolute, and relative where meaningful), which is a
deterministic, documented function of two recorded numbers.

Two sources are accepted for every report: the dedicated artifacts above (PDF §4
layout) and, when those are absent, the team run record ``run.json`` written by
``neuralcompact/pipeline.py`` (its ``metrics`` object is the template benchmark
report: ``fit``, ``physics``, ``figures_of_merit``, ``spice``). Accepted report
shapes are documented in docs/ali/integration_contracts.md.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from ..exceptions import ArtifactNotFoundError, ArtifactTooLargeError, CorruptArtifactError
from ..schemas import (
    BenchmarkResponse,
    CheckStatus,
    MetricsResponse,
    MetricValue,
    PhysicsCheckRow,
    PhysicsResponse,
    Provenance,
    SimulationResponse,
    SpiceRow,
    finite_or_none,
)
from ..storage import RunStore


@dataclass(frozen=True)
class MetricSpec:
    name: str
    label: str
    unit: str | None
    aliases: tuple[str, ...] = ()
    relative_error_meaningful: bool = False


ACCURACY_SPECS: tuple[MetricSpec, ...] = (
    MetricSpec("mae", "MAE", "A", ("mae_a", "mae_on")),
    MetricSpec("rmse", "RMSE", "A", ("rmse_a", "rmse_on")),
    MetricSpec("nrmse", "NRMSE (on-region)", "fraction", ("nrmse_on",)),
    MetricSpec("log_rmse", "Log-RMSE", "dec", ("log_rmse_dec", "logrmse", "ids_log_rmse_decades", "log_rmse_decades")),
    MetricSpec("max_rel_error", "Max relative error (on-region)", "fraction", ("max_rel_err", "max_relative_error")),
    MetricSpec("iv_transfer_log_rmse", "I–V transfer log-RMSE", "dec"),
    MetricSpec("iv_output_log_rmse", "I–V output log-RMSE", "dec"),
    MetricSpec("cv_error", "C–V fit error", "fraction", ("cv_fit_error",)),
    MetricSpec("ids_relative_rmse", "Ids relative RMSE", "fraction", ("relative_rmse",)),
    MetricSpec("qg_relative_rmse", "Qg relative RMSE", "fraction"),
    MetricSpec("qd_relative_rmse", "Qd relative RMSE", "fraction"),
    MetricSpec("qs_relative_rmse", "Qs relative RMSE", "fraction"),
    MetricSpec("loop_i_log_rmse_decades", "I–V loop log-RMSE", "dec"),
    MetricSpec("loop_state_rmse", "State w RMSE along the loop", None),
    MetricSpec("grid_i_log_rmse_decades", "I(V, w) grid log-RMSE", "dec"),
    MetricSpec("grid_dwdt_relative_rmse", "dw/dt grid relative RMSE", "fraction"),
)
OPTIONAL_FOM = {"v_set", "v_reset", "on_off_ratio", "hysteresis_area", "r_lrs", "r_hrs", "ron_roff"}
# Accuracy specs that are only listed when the report actually contains them.
OPTIONAL_ACCURACY = {
    "ids_relative_rmse", "qg_relative_rmse", "qd_relative_rmse", "qs_relative_rmse",
    "loop_i_log_rmse_decades", "loop_state_rmse", "grid_i_log_rmse_decades", "grid_dwdt_relative_rmse",
}
FINFET_FOM_SPECS: tuple[MetricSpec, ...] = (
    MetricSpec("vth_lin", "Vth (linear, Vds=0.05 V)", "V", ("vth", "vth_lin_v")),
    MetricSpec("vth_sat", "Vth (saturation)", "V", ("vth_sat_v",)),
    MetricSpec("ss", "Subthreshold swing", "mV/dec", ("subthreshold_swing", "ss_mv_per_dec"), True),
    MetricSpec("dibl", "DIBL", "mV/V", ("dibl_mv_per_v",)),
    MetricSpec("ion", "Ion", "A", ("i_on", "ion_a"), True),
    MetricSpec("ioff", "Ioff", "A", ("i_off", "ioff_a"), True),
    MetricSpec("ion_ioff", "Ion/Ioff", "ratio", ("ion_ioff_ratio", "on_off_ratio"), True),
)
RRAM_FOM_SPECS: tuple[MetricSpec, ...] = (
    MetricSpec("r_lrs", "LRS resistance", "Ω", ("lrs_resistance",), True),
    MetricSpec("r_hrs", "HRS resistance", "Ω", ("hrs_resistance",), True),
    MetricSpec("ron_roff", "Ron/Roff", "ratio", ("ron_roff_ratio",), True),
    MetricSpec("v_set", "Set voltage", "V", ("v_set_v",)),
    MetricSpec("v_reset", "Reset voltage", "V", ("v_reset_v",)),
    MetricSpec("on_off_ratio", "On/off ratio at V_read", "ratio", (), True),
    MetricSpec("hysteresis_area", "Hysteresis area", "V·A"),
)
PERFORMANCE_SPECS: tuple[MetricSpec, ...] = (
    MetricSpec("latency_batch1_ms", "Inference latency (batch 1)", "ms", ("latency_ms_batch1",)),
    MetricSpec("latency_batch10000_ms", "Inference latency (batch 10 000)", "ms", ("latency_ms_batch10000",)),
    MetricSpec("training_time_s", "GPU training time (sacct Elapsed)", "s", ("train_time_s", "gpu_training_time_s")),
    MetricSpec("peak_gpu_memory_gb", "Peak GPU memory", "GB", ("peak_gpu_mem_gb",)),
)

PHYSICS_LABELS: dict[str, tuple[str, str]] = {
    "zero_current": ("Zero-current constraint", "Ids must vanish at Vds = 0 (no energy source at zero drain bias)."),
    "gummel_symmetry": ("Gummel symmetry test (GST)", "Vd=+Vx, Vs=−Vx: current and its 1st–3rd derivatives must be symmetric around Vx=0."),
    "smoothness": ("Derivative smoothness", "No kinks in 2nd/3rd derivatives (kink index on a fine grid)."),
    "monotonicity": ("Monotonicity in Vgs", "∂Ids/∂Vgs ≥ 0 for Vds > 0."),
    "passivity": ("Passivity", "Ids·Vds ≥ 0: the device never delivers power."),
    "charge_conservation": ("Charge conservation", "Qg + Qd + Qs = 0."),
    "odd_symmetry": ("Odd symmetry", "I(−V) = −I(V) at fixed state (bipolar device)."),
    "zero_current_at_zero_bias": ("Zero current at zero bias", "The current must vanish when the terminal biases are zero."),
}
PHYSICS_ALIASES = {
    "zero_current_check": "zero_current",
    "i0": "zero_current",
    "gst": "gummel_symmetry",
    "gummel_symmetry_check": "gummel_symmetry",
    "smoothness_check": "smoothness",
    "kink": "smoothness",
    "monotonicity_check": "monotonicity",
    "passivity_check": "passivity",
    "charge_conservation_check": "charge_conservation",
    "q_cons": "charge_conservation",
}


def _canonical(name: str, specs: tuple[MetricSpec, ...]) -> MetricSpec | None:
    key = name.strip().lower()
    for spec in specs:
        if key == spec.name or key in (a.lower() for a in spec.aliases):
            return spec
    return None


def _value_and_unit(raw: Any) -> tuple[float | None, str | None]:
    """A metric may be a bare number or ``{"value": x, "unit": "..."}``."""
    if isinstance(raw, dict):
        return finite_or_none(raw.get("value", raw.get("mean"))), raw.get("unit") if isinstance(raw.get("unit"), str) else None
    return finite_or_none(raw), None


def _prov(base: Provenance | None, key: str) -> Provenance | None:
    """Provenance for one value; a base key (e.g. ``metrics`` inside run.json) is a prefix."""
    if not base:
        return None
    if base.key:
        key = f"{base.key}{key}" if key.startswith("[") else f"{base.key}.{key}"
    return base.model_copy(update={"key": key})


def _record_report(store: RunStore, run_id: str) -> tuple[dict[str, Any] | None, Provenance | None]:
    """The benchmark report embedded in run.json (``metrics``), with a ``metrics`` key prefix."""
    record, provenance = store.read_run_record(run_id)
    if record is None or provenance is None or not isinstance(record.get("metrics"), dict):
        return None, None
    return record["metrics"], provenance.model_copy(update={"key": "metrics"})


class MetricsService:
    def __init__(self, store: RunStore) -> None:
        self.store = store

    # ------------------------------------------------------------------
    # Benchmark (Polad + Tural FoM)
    # ------------------------------------------------------------------
    def benchmark(self, run_id: str) -> BenchmarkResponse:
        summary = self.store.get_run(run_id)
        try:
            report, provenance = self.store.read_json(run_id, "benchmark.json")
        except ArtifactNotFoundError:
            report, provenance = _record_report(self.store, run_id)
            if report is None:
                return BenchmarkResponse(run_id=run_id, available=False)
        except (CorruptArtifactError, ArtifactTooLargeError) as exc:
            return BenchmarkResponse(run_id=run_id, available=False, error=exc.message)
        if not isinstance(report, dict):
            return BenchmarkResponse(run_id=run_id, available=False, error="benchmark.json is not a JSON object.")

        family = str(report.get("device_family") or summary.template or "").lower()
        is_rram = family.startswith("rram")
        reference_model = report.get("reference_model") or report.get("reference")
        reference_model = reference_model if isinstance(reference_model, str) else None

        block_key = next((k for k in ("metrics", "accuracy", "fit") if isinstance(report.get(k), dict)), None)
        metrics_block = report[block_key] if block_key else report
        accuracy = self._flat_metrics(metrics_block, ACCURACY_SPECS, provenance, block_key or "")

        fom_specs = RRAM_FOM_SPECS if is_rram else FINFET_FOM_SPECS
        foms = self._fom_metrics(report, fom_specs, provenance, reference_model)
        if is_rram:
            # FinFET figures of merit are explicitly not applicable to RRAM (PDF §18.1).
            foms += [
                MetricValue(name=s.name, label=s.label, unit=s.unit, status="not_applicable") for s in FINFET_FOM_SPECS
            ]

        perf_block = report.get("performance") if isinstance(report.get("performance"), dict) else report
        latency = report.get("latency") if isinstance(report.get("latency"), dict) else {}
        merged_perf = {**perf_block, **{f"latency_{k}" if not str(k).startswith("latency") else k: v for k, v in latency.items()}}
        performance = self._flat_metrics(merged_perf, PERFORMANCE_SPECS, provenance, "performance", include_unknown=False)

        return BenchmarkResponse(
            run_id=run_id,
            available=True,
            device_family="rram" if is_rram else (family or None),
            reference_model=reference_model,
            dataset_hash=_str_or_none(report.get("dataset_hash") or summary.dataset_hash),
            eval_protocol=_str_or_none(report.get("eval_protocol") or report.get("split")),
            accuracy=accuracy,
            figures_of_merit=foms,
            performance=performance,
            provenance=provenance,
        )

    def _flat_metrics(
        self,
        block: dict[str, Any],
        specs: tuple[MetricSpec, ...],
        provenance: Provenance,
        prefix: str,
        *,
        include_unknown: bool = True,
    ) -> list[MetricValue]:
        found: dict[str, MetricValue] = {}
        reserved = {"metrics", "accuracy", "fom", "figures_of_merit", "latency", "performance", "reference", "predicted", "model"}
        for key, raw in block.items():
            if not isinstance(key, str) or key in reserved:
                continue
            spec = _canonical(key, specs)
            value, unit = _value_and_unit(raw)
            if spec is None:
                if not include_unknown or value is None or prefix == "":
                    continue
                found[key] = MetricValue(
                    name=key, label=key, value=value, unit=unit, status="available",
                    provenance=_prov(provenance, f"{prefix}.{key}" if prefix else key),
                )
                continue
            found[spec.name] = MetricValue(
                name=spec.name,
                label=spec.label,
                value=value,
                unit=unit or spec.unit,
                status="available" if value is not None else "not_available",
                provenance=_prov(provenance, f"{prefix}.{key}" if prefix else key),
            )
        ordered = [
            found.pop(s.name) if s.name in found else MetricValue(name=s.name, label=s.label, unit=s.unit)
            for s in specs
            if s.name in found or s.name not in OPTIONAL_ACCURACY
        ]
        return ordered + list(found.values())

    def _fom_metrics(
        self, report: dict[str, Any], specs: tuple[MetricSpec, ...], provenance: Provenance, reference_model: str | None
    ) -> list[MetricValue]:
        fom_key = "fom" if report.get("fom") else "figures_of_merit"
        block = report.get("fom") or report.get("figures_of_merit") or {}
        if not isinstance(block, dict):
            block = {}
        # Shape 1: {"model": {...}, "reference": {...}}
        predicted_map = block.get("model") or block.get("predicted")
        reference_map = block.get("reference")
        values: list[MetricValue] = []
        for spec in specs:
            key_used, predicted, reference, unit = None, None, None, None
            if isinstance(predicted_map, dict) or isinstance(reference_map, dict):
                for candidate in (spec.name, *spec.aliases):
                    if isinstance(predicted_map, dict) and candidate in predicted_map:
                        predicted, unit = _value_and_unit(predicted_map[candidate])
                        key_used = f"{fom_key}.model.{candidate}"
                    if isinstance(reference_map, dict) and candidate in reference_map:
                        reference, ref_unit = _value_and_unit(reference_map[candidate])
                        unit = unit or ref_unit
                        key_used = key_used or f"{fom_key}.reference.{candidate}"
            else:
                # Shape 2: {"vth_lin": {"predicted": x, "reference": y, "unit": "V"}} or a bare number.
                # Keys match case-insensitively ("vth_lin_V" from neuralcompact.benchmark.fom_error).
                by_lower = {str(k).lower(): k for k in block}
                for candidate in (spec.name, *spec.aliases):
                    if candidate.lower() in by_lower:
                        original = by_lower[candidate.lower()]
                        raw = block[original]
                        key_used = f"{fom_key}.{original}"
                        if isinstance(raw, dict):
                            predicted = finite_or_none(raw.get("predicted", raw.get("model", raw.get("value"))))
                            reference = finite_or_none(raw.get("reference"))
                            unit = raw.get("unit") if isinstance(raw.get("unit"), str) else None
                        else:
                            predicted = finite_or_none(raw)
                        break
            abs_err = rel_err = None
            if predicted is not None and reference is not None:
                abs_err = abs(predicted - reference)
                if spec.relative_error_meaningful and reference != 0:
                    rel_err = abs_err / abs(reference)
            if key_used is None and spec.name in OPTIONAL_FOM:
                continue
            values.append(
                MetricValue(
                    name=spec.name,
                    label=spec.label,
                    value=predicted,
                    unit=unit or spec.unit,
                    status="available" if predicted is not None else "not_available",
                    reference_value=reference,
                    reference_model=reference_model if reference is not None else None,
                    abs_error=abs_err,
                    rel_error=rel_err,
                    provenance=_prov(provenance, key_used) if key_used else None,
                )
            )
        return values

    # ------------------------------------------------------------------
    # Physics (Tural's checks)
    # ------------------------------------------------------------------
    def physics(self, run_id: str) -> PhysicsResponse:
        self.store.run_dir(run_id)
        try:
            report, provenance = self.store.read_json(run_id, "physics_report.json")
        except ArtifactNotFoundError:
            embedded, base = _record_report(self.store, run_id)
            if embedded is None or not isinstance(embedded.get("physics"), list):
                return PhysicsResponse(run_id=run_id, available=False)
            base = base.model_copy(update={"key": "metrics.physics"})
            rows = []
            for index, item in enumerate(embedded["physics"]):
                if isinstance(item, dict) and isinstance(item.get("check"), str):
                    rows.append(self._physics_row(item["check"], item, base, f"[{index}]"))
            decided = [r.status for r in rows if r.status in ("pass", "fail")]
            overall = "fail" if "fail" in decided else ("pass" if decided else "not_available")
            return PhysicsResponse(run_id=run_id, available=True, overall_status=overall, checks=rows, provenance=base)
        except (CorruptArtifactError, ArtifactTooLargeError) as exc:
            return PhysicsResponse(run_id=run_id, available=False, error=exc.message)
        if not isinstance(report, dict):
            return PhysicsResponse(run_id=run_id, available=False, error="physics_report.json is not a JSON object.")

        raw_checks: list[tuple[str, Any, str]] = []
        if isinstance(report.get("checks"), list):
            for index, item in enumerate(report["checks"]):
                name = item.get("name", item.get("check")) if isinstance(item, dict) else None
                if isinstance(name, str):
                    raw_checks.append((name, item, f"checks[{index}]"))
        else:
            source = report.get("checks") if isinstance(report.get("checks"), dict) else report
            prefix = "checks." if source is not report else ""
            for name, item in source.items():
                if isinstance(item, dict):
                    raw_checks.append((name, item, f"{prefix}{name}"))

        rows = [self._physics_row(name, item, provenance, key) for name, item, key in raw_checks]
        overall = _status_from(report.get("overall_pass", report.get("physics_pass", report.get("passed"))))
        if overall is None:
            decided = [r.status for r in rows if r.status in ("pass", "fail")]
            overall = "fail" if "fail" in decided else ("pass" if decided else "not_available")
        return PhysicsResponse(run_id=run_id, available=True, overall_status=overall, checks=rows, provenance=provenance)

    @staticmethod
    def _physics_row(name: str, item: dict[str, Any], provenance: Provenance, key: str) -> PhysicsCheckRow:
        canonical = PHYSICS_ALIASES.get(name.lower(), name.lower())
        label, explanation = PHYSICS_LABELS.get(canonical, (name, None))
        status: CheckStatus
        if item.get("applicable") is False:
            status = "not_applicable"
        else:
            status = _status_from(item.get("passed", item.get("pass", item.get("ok", item.get("status"))))) or "not_available"
        value = finite_or_none(item.get("value", item.get("measured", item.get("metric", item.get("max_rel_d1_jump")))))
        details = item.get("explanation") or item.get("details") or item.get("message") or item.get("note")
        if canonical == "smoothness" and "d2_sign_changes" in item:
            details = (
                f"{details + '; ' if details else ''}max relative jump of dI/dx = {item.get('max_rel_d1_jump')}, "
                f"2nd-derivative sign changes = {item.get('d2_sign_changes')}"
            )
        if isinstance(item.get("along"), str):
            label = f"{label} (along {item['along']})"
        return PhysicsCheckRow(
            name=canonical,
            label=label,
            value=value,
            tolerance=finite_or_none(item.get("tolerance", item.get("threshold", item.get("tol")))),
            unit=item.get("unit") if isinstance(item.get("unit"), str) else None,
            status=status,
            explanation=str(details)[:500] if details else explanation,
            provenance=_prov(provenance, key),
        )

    def metrics(self, run_id: str) -> MetricsResponse:
        return MetricsResponse(run_id=run_id, benchmark=self.benchmark(run_id), physics=self.physics(run_id))

    # ------------------------------------------------------------------
    # Export and SPICE (Samur)
    # ------------------------------------------------------------------
    def simulation(self, run_id: str) -> SimulationResponse:
        self.store.run_dir(run_id)
        errors: list[str] = []
        export_metrics: list[MetricValue] = []
        export_details: dict[str, Any] = {}
        export_prov = None
        try:
            export, export_prov = self.store.read_json(run_id, "export/export_report.json")
            if isinstance(export, dict):
                equivalence = export.get("equivalence") if isinstance(export.get("equivalence"), dict) else {}
                for key, label, unit in (
                    ("max_rel_error", "Equivalence: max relative error (PyTorch vs ngspice)", "fraction"),
                    ("derivative_error", "Equivalence: derivative error", "fraction"),
                    ("n_points", "Equivalence: bias points compared", "points"),
                ):
                    value = finite_or_none(equivalence.get(key))
                    export_metrics.append(
                        MetricValue(
                            name=f"equivalence_{key}", label=label, unit=unit, value=value,
                            status="available" if value is not None else "not_available",
                            provenance=_prov(export_prov, f"equivalence.{key}"),
                        )
                    )
                for key in ("openvaf_version", "weights_sha256", "warnings", "passed"):
                    if key in export:
                        export_details[key] = export[key]
                if "passed" in equivalence:
                    export_details["equivalence_passed"] = equivalence["passed"]
            else:
                errors.append("export_report.json is not a JSON object.")
        except ArtifactNotFoundError:
            pass
        except (CorruptArtifactError, ArtifactTooLargeError) as exc:
            errors.append(exc.message)

        spice_rows: list[SpiceRow] = []
        spice_prov = None
        try:
            spice, spice_prov = self.store.read_json(run_id, "spice/spice_report.json")
            circuits = spice.get("circuits") if isinstance(spice, dict) else None
            if isinstance(circuits, list):
                for index, item in enumerate(circuits[:200]):
                    if not isinstance(item, dict):
                        continue
                    spice_rows.append(
                        SpiceRow(
                            circuit=str(item.get("circuit", "?"))[:40],
                            model=str(item.get("model", "?"))[:40],
                            convergence_rate=finite_or_none(item.get("convergence_rate")),
                            median_runtime_s=finite_or_none(item.get("median_runtime_s")),
                            iqr_runtime_s=finite_or_none(item.get("iqr_runtime_s")),
                            newton_iterations=finite_or_none(item.get("newton_iterations")),
                            n_repeats=item.get("n_repeats") if isinstance(item.get("n_repeats"), int) else None,
                            n_scenarios=item.get("n_scenarios") if isinstance(item.get("n_scenarios"), int) else None,
                            provenance=_prov(spice_prov, f"circuits[{index}]"),
                        )
                    )
            elif spice is not None:
                errors.append("spice_report.json has no 'circuits' list.")
        except ArtifactNotFoundError:
            pass
        except (CorruptArtifactError, ArtifactTooLargeError) as exc:
            errors.append(exc.message)

        if spice_prov is None:
            embedded, base = _record_report(self.store, run_id)
            check = embedded.get("spice") if embedded else None
            if isinstance(check, dict):
                spice_prov = base.model_copy(update={"key": "metrics.spice"})
                status = str(check.get("status", "")).lower()
                spice_rows.append(
                    SpiceRow(
                        circuit="testbench (template)",
                        model="neural (Verilog-A)",
                        convergence_rate=1.0 if status == "passed" else (0.0 if status == "failed" else None),
                        median_runtime_s=finite_or_none(check.get("wall_seconds")),
                        newton_iterations=finite_or_none(check.get("newton_iterations")),
                        n_repeats=1 if status in ("passed", "failed") else None,
                        provenance=spice_prov,
                    )
                )
                if status == "skipped":
                    errors.append(f"SPICE convergence check skipped: {str(check.get('reason', 'no reason recorded'))[:200]}")
                elif status == "failed":
                    errors.append(f"SPICE convergence check failed at stage '{check.get('stage', 'simulate')}'.")

        artifacts = self.store.list_artifacts(run_id)
        curves = [a.path for a in artifacts if a.kind == "csv"]
        va = next((a.path for a in artifacts if a.kind == "verilog_a"), None)
        return SimulationResponse(
            run_id=run_id,
            export_available=export_prov is not None,
            export=export_metrics,
            export_details=export_details,
            export_provenance=export_prov,
            spice_available=spice_prov is not None,
            spice_rows=spice_rows,
            spice_provenance=spice_prov,
            verilog_a_path=va,
            curve_artifacts=curves,
            errors=errors,
        )


def _status_from(raw: Any) -> CheckStatus | None:
    if isinstance(raw, bool):
        return "pass" if raw else "fail"
    if isinstance(raw, str):
        text = raw.strip().lower()
        if text in {"pass", "passed", "ok", "true"}:
            return "pass"
        if text in {"fail", "failed", "false", "violation"}:
            return "fail"
        if text in {"n/a", "not_applicable", "na"}:
            return "not_applicable"
    return None


def _str_or_none(value: Any) -> str | None:
    return value[:200] if isinstance(value, str) and value else None
