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

import numpy as np

from neuralcompact import runs
from neuralcompact.benchmark import metrics
from neuralcompact.export.parity import check_parity
from neuralcompact.export.verilog_a import to_verilog_a
from neuralcompact.inference import numpy_predict
from neuralcompact.spice.convergence import spice_convergence
from neuralcompact.spice.dc_parity import spice_dc_parity
from neuralcompact.templates import get_template
from neuralcompact.training.baselines import BASELINE_TYPES, fit_baseline
from neuralcompact.training.splits import split_for_training


def _fit_metrics(predict, data, outputs: list[str],
                 log_exclude_zero: str | None = None) -> dict[str, dict[str, float]]:
    """Per-output error metrics of ``predict`` on one split.

    ``log_exclude_zero`` names an input (FinFET: ``vds``) whose zero rows are left out of
    ``log_rmse_decades`` (team plan 18.1: log-RMSE over Vds > 0). At Vds = 0 the reference
    current is exactly 0, so the log error there only measures the floor value; current at
    zero bias is reported separately by the physics checks.
    """
    y = predict(data.X)
    keep = (data.col(log_exclude_zero) != 0) if log_exclude_zero else np.ones(len(y), bool)
    return {name: {"rmse": metrics.rmse(y[:, j], data.Y[:, j]),
                   "log_rmse_decades": metrics.log_rmse(y[keep, j], data.Y[keep, j]),
                   "relative_rmse": metrics.relative_rmse(y[:, j], data.Y[:, j])}
            for j, name in enumerate(outputs)}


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


def execute_run(record: dict[str, Any], resume: bool = False) -> dict[str, Any]:
    """Train, benchmark and export for a prepared run; always ends in a saved record.

    Checkpoints go to ``runs/<id>/checkpoints/{last,best}.pt``. If training stops early on
    its time budget or a Slurm signal, the run is saved with status ``timeout``; call
    ``execute_run(get_run(id), resume=True)`` to continue it from ``last.pt``.
    """
    tpl = get_template(record["template"])
    config = record["config"]
    model_cfg, train_cfg = config["model"], config["training"]

    try:
        t0 = time.perf_counter()
        data = tpl.load_data(config["data_source"], **config["data_options"])
        train_data, val_data, test_data, split_info = split_for_training(data, train_cfg)
        baseline = model_cfg.get("type") in BASELINE_TYPES
        if baseline:  # M1: classical regression, no torch, no checkpoints, no export
            params, train_info = fit_baseline(train_data, val_data, model_cfg, train_cfg)
        else:
            from neuralcompact.training.trainer import train  # torch imported here, lazily

            ckpt_dir = runs.runs_dir() / record["id"] / "checkpoints"
            model, train_info = train(tpl, train_data, val_data, model_cfg, train_cfg,
                                      checkpoint_dir=ckpt_dir, resume=resume)
        if train_info["interrupted"]:
            record.update(status="timeout", training=train_info,
                          error=f"training stopped at epoch {train_info['epochs_run']} of "
                                f"{train_cfg.get('epochs')} (time budget or signal); "
                                "resume from checkpoints/last.pt")
            runs.save_run(record)
            return runs.get_run(record["id"])
        if not baseline:
            params = model.export_params()
        predict = numpy_predict(params)  # benchmark the exact function that gets exported

        report = tpl.benchmark(predict, data)
        log_excl = tpl.spec.get("benchmark", {}).get("log_rmse_exclude_zero")
        report["fit_validation"] = _fit_metrics(predict, val_data, tpl.outputs, log_excl)
        if test_data is not None:  # held-out curves: never used for training or model choice
            report["fit_test"] = _fit_metrics(predict, test_data, tpl.outputs, log_excl)

        export_cfg = tpl.spec.get("export")
        artifacts = {"model": runs.write_artifact(record["id"], "model.json", json.dumps(params))}
        if baseline:  # plan 13.2: baselines are accuracy references, not SPICE models
            report["export"] = {"verilog_a": "skipped: classical baselines are not exported"}
        elif export_cfg:
            va = to_verilog_a(params, tpl.inputs, tpl.outputs, export_cfg)
            artifacts["verilog_a"] = runs.write_artifact(record["id"], "model.va", va)
            report["verilog_a_parity"] = check_parity(params, tpl.inputs, tpl.outputs,
                                                      export_cfg, data.X, va_text=va)
            report["spice_dc_parity"] = spice_dc_parity(va, params, tpl.inputs, tpl.outputs,
                                                        export_cfg, tpl.spec["data"].get("sweep", {}))
            tb = export_cfg.get("testbench")
            if tb:
                report["spice"] = spice_convergence(va, (tpl.root / tb).read_text())

        record.pop("error", None)  # a resumed run no longer carries the timeout message
        record.update(status="completed", metrics=report, artifacts=artifacts,
                      training={k: v for k, v in train_info.items()},
                      data={"source": data.source, "n_points": len(data.X),
                            "n_train": len(train_data.X), "n_val": len(val_data.X),
                            "n_test": len(test_data.X) if test_data is not None else 0,
                            "split": split_info},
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
    ap.add_argument("--model", dest="model_type", default=None,
                    help="model type: mlp (template default), pinn_soft, pcnn_hard, pcnn_sobolev, "
                         "poly_ridge or lgbm")
    ap.add_argument("--seed", type=int, default=None)
    ap.add_argument("--physics-weight", action="append", default=[], metavar="TYPE=W",
                    help="override a template penalty weight, e.g. smoothness=0 (repeatable)")
    args = ap.parse_args()

    model_over: dict[str, Any] = {}
    if args.hidden:
        model_over["hidden"] = args.hidden
    if args.model_type:
        model_over["type"] = args.model_type
    train_over: dict[str, Any] = {}
    if args.epochs:
        train_over["epochs"] = args.epochs
    if args.seed is not None:
        train_over["seed"] = args.seed
    if args.physics_weight:
        try:
            train_over["physics_weights"] = {k: float(v) for k, v in
                                             (item.split("=", 1) for item in args.physics_weight)}
        except ValueError:
            ap.error("--physics-weight expects TYPE=NUMBER, e.g. smoothness=0")
    rec = run_experiment(args.template, data_source=args.source,
                         model_overrides=model_over or None, train_overrides=train_over or None)
    print(json.dumps({k: rec[k] for k in ("id", "status", "error") if k in rec}, indent=2))
    if rec.get("metrics"):
        print(json.dumps(rec["metrics"], indent=2))


if __name__ == "__main__":
    main()
