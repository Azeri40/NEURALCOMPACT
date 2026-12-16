# Architecture

## Principle: the LLM never produces numbers

The agent (Claude, `backend/app/agent/`) can only act through five tools:
`list_templates`, `describe_template`, `run_experiment`, `get_run`, `list_runs`.
Every experiment goes through `neuralcompact.pipeline.run_experiment`, which writes an
immutable run record. Grounding is enforced three ways:

1. **System prompt**: every number must be copied from a tool result and cite its run id.
2. **Run records**: `runs/<id>/run.json` stores config, metrics, timings, errors; `model.json`
   and `model.va` store the model itself. Anyone can re-run the same config.
3. **Post-check**: `ungrounded_numbers()` scans the answer for numbers absent from tool
   results; the API returns them so the UI can warn.

## Experiment pipeline

```
template.yaml + overrides
      │
      ▼
load_data(source)  ── synthetic | ngspice (BSIM-CMG) | dataset CSV
      │
split train/val/test  ── curve holdout for FinFET (training/splits.py); random for RRAM
      │
train()  ── model.type = mlp (default): CompactMLP: standardise → MLP → de-standardise →
      │                       inverse transform (asinh for currents); hard_zero_outputs → I(0,0)=0
      │      model.type = pcnn_hard: Ids = Vds·exp(h_sym(Vgs, Vgd)) (training/pcnn.py):
      │                       Ids(Vgs, 0) = 0, source/drain symmetry and sign hold exactly;
      │                       other outputs (charges) from an auxiliary CompactMLP
      │      loss = masked latent MSE + Σ weight × physics penalty (constraints in template.yaml)
      │      model.type = pinn_soft (M3): MLP + soft I(Vds=0), symmetry, monotonicity penalties
      │                       on fresh collocation points (training/physics_losses.py)
      │      model.type = pcnn_sobolev (M5): Hard-PCNN + gm/gds (Sobolev) loss against
      │                       finite-difference derivatives of the training rows
      │      model.type = poly_ridge | lgbm: classical baselines M1 (training/baselines.py),
      │                       log10(Ids) on Vds > 0, no constraints, no torch
      ▼
export_params() ──▶ numpy_predict()  (the exact function that is benchmarked and exported)
      │
template.benchmark(predict, data)  ── fit / physics / figures_of_merit (+ template extras)
      │
to_verilog_a()  ──▶ spice_convergence()  (OpenVAF → OSDI → ngspice testbench; skipped if absent;
                                          never for baselines: they are accuracy references only)
      │
runs/<id>/run.json
```

## Why benchmarks take a `predict` function

`DeviceTemplate.benchmark(predict, data)` only needs a numpy callable. That means:
- The benchmark runs without PyTorch (the API host can re-benchmark stored models).
- Any model family (other architectures, table models, a reference compact model) can
  be scored with the same code, so comparisons are fair.

## Standard report shape

```json
{
  "fit": {"<metric>": float},
  "physics": [{"check": "...", "passed": bool, "value": float, "tol": float}],
  "figures_of_merit": {"<fom>": {"reference": f, "model": f, "abs_error": f, "rel_error": f}},
  "fit_validation": {"<output>": {"rmse": f, "log_rmse_decades": f, "relative_rmse": f}},
  "fit_test": {"<output>": {"rmse": f, "log_rmse_decades": f, "relative_rmse": f}},
  "spice": {"status": "passed|failed|skipped", "wall_seconds": f, "newton_iterations": int}
}
```

Templates may add keys (RRAM adds `loop` for plotting).

`fit_validation` is measured on the validation split (used for early stopping and tuning).
`fit_test` is only present for a curve-holdout split: it is measured on whole held-out
curves that were never used for training or model selection, so quote it as the
generalisation result. `fit`, `physics` and `figures_of_merit` are still computed on the
full data set (train + val + test). The run record's `data.split` lists the held-out
curve values (see `neuralcompact/training/splits.py`).

## Comparing models (plan tables T1–T3)

```
python -m neuralcompact.benchmark.compare finfet --out experiments/compare --plots
```

Re-scores every completed run from its `model.json` with one metric script, on the test
split rebuilt from the run's own config, and refuses runs whose test rows differ. Runs are
grouped by `model.label` (e.g. ablation IDs) or `model.type`; cells are mean ± std over
seeds. Writes `compare.md` (tables T1 accuracy, T2 physics, T3 figures of merit, cost and
latency), `compare.json` (every run's numbers) and optionally `curves.png`. Metric
definitions are in the module docstring.

## HP search and ablation (`neuralcompact/experiments/`)

```
python -m neuralcompact.experiments.hp_search finfet --space experiments/hp_space.yaml --model pcnn_hard
python -m neuralcompact.experiments.ablation --plan experiments/ablation_plan.yaml
```

Both drive ordinary pipeline runs (so they appear in the run store and dashboard) and log
`results.jsonl` in their output folder, so re-running the same command after a crash or a
Slurm time limit skips finished work and resumes an interrupted run from `last.pt`.
- HP search: random search over the plan's space; trial *i* is sampled from its own seed,
  so trials are fixed in advance. Selection is by validation log-RMSE only; the summary
  leaves test metrics out.
- Ablation: A0–A7 from `experiments/ablation_plan.yaml` × seeds, labelled by ID. A changed
  config (hash) is re-run instead of reusing stale runs. Writes table T5 (with Welch
  t-test p-value and Cohen's d vs A0) followed by T1–T3 for the same runs.

## Deployment

See `render.yaml`. The API is one Python web service; the UI is a static site. Training
runs in-process (FastAPI background task for `POST /api/runs`; synchronous inside agent
calls). For heavier sweeps, move `execute_run` to a worker (e.g. a Render background worker
plus a queue) and keep the API thin. On Render's free tier `runs/` does not persist.
