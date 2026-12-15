"""End-to-end experiment: template -> data -> train -> benchmark -> export -> logged run.

This is the single entry point the agent's ``run_experiment`` tool calls, and the CLI::

    python -m neuralcompact.pipeline finfet --epochs 300
"""

from __future__ import annotations

import argparse
import json
import time
import traceback
from typing import Any

from neuralcompact import runs
from neuralcompact.benchmark import metrics
from neuralcompact.export.parity import check_parity
from neuralcompact.export.verilog_a import to_verilog_a
from neuralcompact.inference import numpy_predict
from neuralcompact.spice.convergence import spice_convergence
from neuralcompact.spice.dc_parity import spice_dc_parity
from neuralcompact.templates import get_template


def prepare_run(template_name: str, data_source: str | None = None,
                data_options: dict[str, Any] | None = None,
                model_overrides: dict[str, Any] | None = None,
                train_overrides: dict[str, Any] | None = None) -> dict[str, Any]:
    """Resolve the full config and create the run record (status ``running``)."""
    tpl = get_template(template_name)
    config = {"data_source": data_source or tpl.spec["data"]["default_source"],
              "data_options": data_options or {},
              "model": tpl.config("model", model_overrides),
              "training": tpl.config("training", train_overrides)}
    return runs.new_run(template_name, config)


def execute_run(record: dict[str, Any]) -> dict[str, Any]:
    """Train, benchmark and export for a prepared run; always ends in a saved record."""
    tpl = get_template(record["template"])
    config = record["config"]
    model_cfg, train_cfg = config["model"], config["training"]

    try:
        from neuralcompact.training.trainer import train  # torch imported here, lazily

        t0 = time.perf_counter()
        data = tpl.load_data(config["data_source"], **config["data_options"])
        train_data, val_data = data.split(train_cfg.get("val_fraction", 0.2),
                                          int(train_cfg.get("seed", 0)))
        model, train_info = train(tpl, train_data, val_data, model_cfg, train_cfg)
        params = model.export_params()
        predict = numpy_predict(params)  # benchmark the exact function that gets exported

        report = tpl.benchmark(predict, data)
        yv = predict(val_data.X)
        report["fit_validation"] = {
            name: {"rmse": metrics.rmse(yv[:, j], val_data.Y[:, j]),
                   "log_rmse_decades": metrics.log_rmse(yv[:, j], val_data.Y[:, j]),
                   "relative_rmse": metrics.relative_rmse(yv[:, j], val_data.Y[:, j])}
            for j, name in enumerate(tpl.outputs)
        }

        export_cfg = tpl.spec.get("export")
        artifacts = {"model": runs.write_artifact(record["id"], "model.json", json.dumps(params))}
        if export_cfg:
            va = to_verilog_a(params, tpl.inputs, tpl.outputs, export_cfg)
            artifacts["verilog_a"] = runs.write_artifact(record["id"], "model.va", va)
            report["verilog_a_parity"] = check_parity(params, tpl.inputs, tpl.outputs,
                                                      export_cfg, data.X, va_text=va)
            report["spice_dc_parity"] = spice_dc_parity(va, params, tpl.inputs, tpl.outputs,
                                                        export_cfg, tpl.spec["data"].get("sweep", {}))
            tb = export_cfg.get("testbench")
            if tb:
                report["spice"] = spice_convergence(va, (tpl.root / tb).read_text())

        record.update(status="completed", metrics=report, artifacts=artifacts,
                      training={k: v for k, v in train_info.items()},
                      data={"source": data.source, "n_points": len(data.X),
                            "n_train": len(train_data.X), "n_val": len(val_data.X)},
                      wall_seconds=time.perf_counter() - t0)
    except Exception as exc:  # the failure itself is a logged result
        record.update(status="failed", error=f"{type(exc).__name__}: {exc}",
                      traceback=traceback.format_exc()[-4000:])
    runs.save_run(record)
    return runs.get_run(record["id"])


def run_experiment(template_name: str, data_source: str | None = None,
                   data_options: dict[str, Any] | None = None,
                   model_overrides: dict[str, Any] | None = None,
                   train_overrides: dict[str, Any] | None = None) -> dict[str, Any]:
    """Prepare + execute synchronously. Returns the final run record."""
    return execute_run(prepare_run(template_name, data_source, data_options,
                                   model_overrides, train_overrides))


def main() -> None:
    ap = argparse.ArgumentParser(description="Run one neural compact-model experiment")
    ap.add_argument("template")
    ap.add_argument("--source", default=None)
    ap.add_argument("--epochs", type=int, default=None)
    ap.add_argument("--hidden", type=int, nargs="+", default=None)
    args = ap.parse_args()
    rec = run_experiment(
        args.template, data_source=args.source,
        model_overrides={"hidden": args.hidden} if args.hidden else None,
        train_overrides={"epochs": args.epochs} if args.epochs else None,
    )
    print(json.dumps({k: rec[k] for k in ("id", "status", "error") if k in rec}, indent=2))
    if rec.get("metrics"):
        print(json.dumps(rec["metrics"], indent=2))


if __name__ == "__main__":
    main()
