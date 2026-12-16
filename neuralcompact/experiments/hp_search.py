"""Hyper-parameter random search (team plan 8.3 step 7, 13.2; textbook 5.5-5.6).

    python -m neuralcompact.experiments.hp_search finfet --space experiments/hp_space.yaml \
        --out experiments/hp/pcnn_hard

Protocol
    * Random search, not grid search: with a fixed budget (30 trials) it tries 30 distinct
      values of every hyper-parameter instead of a few, which matters when only some of them
      really affect the result (Bergstra & Bengio 2012).
    * Selection uses ONLY the validation log-RMSE (Vds > 0) of the curve-holdout split. The
      summary deliberately leaves the test metrics out, so the choice cannot be influenced by
      the test set; the test set is looked at once, for the final model (plan: "test-B only
      final").
    * Each trial is an ordinary pipeline run (status, metrics and model land in the run store
      and the dashboard) labelled ``hp-<name>-<trial>``.

Space (YAML/JSON; defaults = the plan's space)
    model_type: pcnn_hard          # which model family is tuned
    trials: 30
    sampler_seed: 0
    width: [32, 64, 128]           # choice
    depth: [2, 3, 4]               # choice  -> hidden = [width] * depth
    lr: [3.0e-4, 3.0e-3]           # log-uniform
    activation: [tanh, silu]       # choice
    soft_lambda: [1.0e-3, 1.0e-1]  # log-uniform, pinn_soft only (all three lambdas)
    sobolev_weight: [1.0e-3, 1.0e-1]  # log-uniform, pcnn_sobolev only
    model: {}                      # fixed model overrides for every trial
    training: {}                   # fixed training overrides (e.g. physics_weights)

Resume
    Trial i is sampled from its own generator seeded (sampler_seed, i), so every trial's
    config is fixed in advance and independent of the others. ``results.jsonl`` records
    "started" before and the result after each trial; restarting the command skips finished
    trials and resumes an interrupted one from its ``checkpoints/last.pt``.
"""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
from typing import Any

import numpy as np
import yaml

from neuralcompact import runs
from neuralcompact.pipeline import execute_run, prepare_run

DEFAULT_SPACE: dict[str, Any] = {
    "model_type": "pcnn_hard", "trials": 30, "sampler_seed": 0,
    "width": [32, 64, 128], "depth": [2, 3, 4], "lr": [3e-4, 3e-3],
    "activation": ["tanh", "silu"], "soft_lambda": [1e-3, 1e-1],
    "sobolev_weight": [1e-3, 1e-1], "model": {}, "training": {}, "score_output": "ids",
}


def load_space(path: str | Path | None) -> dict[str, Any]:
    space = dict(DEFAULT_SPACE)
    if path:
        space.update(yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {})
    return space


def _log_uniform(rng: np.random.Generator, lo: float, hi: float) -> float:
    return float(math.exp(rng.uniform(math.log(lo), math.log(hi))))


def sample_trial(space: dict[str, Any], i: int) -> dict[str, dict[str, Any]]:
    """Model and training overrides of trial ``i`` (deterministic, independent of others)."""
    rng = np.random.default_rng([int(space["sampler_seed"]), i])
    kind = space["model_type"]
    model = {**space["model"], "type": kind,
             "hidden": [int(rng.choice(space["width"]))] * int(rng.choice(space["depth"])),
             "activation": str(rng.choice(space["activation"]))}
    training = {**space["training"], "lr": _log_uniform(rng, *space["lr"])}
    if kind == "pinn_soft":
        lam = _log_uniform(rng, *space["soft_lambda"])
        training["soft_physics"] = {**training.get("soft_physics", {}),
                                    "zero_vds": lam, "symmetry": lam, "monotonic": lam}
    if kind == "pcnn_sobolev":
        training["sobolev"] = {**training.get("sobolev", {}),
                               "weight": _log_uniform(rng, *space["sobolev_weight"])}
    return {"model": model, "training": training}


def _read_log(path: Path) -> dict[int, dict[str, Any]]:
    """Last entry per trial from results.jsonl."""
    last: dict[int, dict[str, Any]] = {}
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                e = json.loads(line)
                last[e["trial"]] = e
    return last


def _append(path: Path, entry: dict[str, Any]) -> None:
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(runs._jsonable(entry)) + "\n")


def _score(record: dict[str, Any], output: str) -> float | None:
    try:
        return float(record["metrics"]["fit_validation"][output]["log_rmse_decades"])
    except (KeyError, TypeError, ValueError):
        return None


def run_search(template: str, space: dict[str, Any], out_dir: str | Path,
               name: str | None = None) -> dict[str, Any]:
    """Run (or continue) the search and write the summary; returns the summary dict."""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    (out / "space.json").write_text(json.dumps(space, indent=2, default=str))
    log_path = out / "results.jsonl"
    name = name or space["model_type"]
    done = _read_log(log_path)

    for i in range(int(space["trials"])):
        prev = done.get(i)
        if prev and prev["status"] in ("completed", "failed"):
            continue  # finished in an earlier session
        cfg = sample_trial(space, i)
        if prev and prev.get("run_id"):  # interrupted: continue that run (from last.pt if any)
            record = runs.get_run(prev["run_id"])
            resume = (runs.runs_dir() / record["id"] / "checkpoints" / "last.pt").is_file()
        else:
            record = prepare_run(template, model_overrides={**cfg["model"],
                                                            "label": f"hp-{name}-{i:02d}"},
                                 train_overrides=cfg["training"])
            resume = False
            _append(log_path, {"trial": i, "status": "started", "run_id": record["id"],
                               "config": cfg})
        record = execute_run(record, resume=resume)
        _append(log_path, {"trial": i, "status": record["status"], "run_id": record["id"],
                           "config": cfg, "val_log_rmse": _score(record, space["score_output"]),
                           "train_seconds": (record.get("training") or {}).get("train_seconds"),
                           "error": record.get("error")})
        if record["status"] == "timeout":
            break  # out of time: the next session resumes this trial

    summary = summarize(_read_log(log_path), int(space["trials"]))
    (out / "summary.json").write_text(json.dumps(runs._jsonable(summary), indent=2))
    (out / "summary.md").write_text(summary_markdown(summary, name), encoding="utf-8")
    return summary


def summarize(entries: dict[int, dict[str, Any]], n_trials: int) -> dict[str, Any]:
    finished = [e for e in entries.values() if e["status"] == "completed"
                and e.get("val_log_rmse") is not None]
    ranked = sorted(finished, key=lambda e: e["val_log_rmse"])
    return {"n_trials": n_trials, "n_completed": len(finished),
            "n_failed": sum(e["status"] == "failed" for e in entries.values()),
            "pending": sorted(i for i in range(n_trials)
                              if entries.get(i, {}).get("status") not in ("completed", "failed")),
            "best": ranked[0] if ranked else None, "ranked": ranked,
            "selection": "validation log-RMSE (Vds > 0) only; test metrics not used"}


def summary_markdown(summary: dict[str, Any], name: str) -> str:
    lines = [f"# HP search: {name}", "",
             (f"{summary['n_completed']}/{summary['n_trials']} trials completed, "
             f"{summary['n_failed']} failed, pending: {summary['pending'] or 'none'}. "
             f"Selection: {summary['selection']}."), "",
             "| rank | trial | val log-RMSE [dec] | hidden | activation | lr | extra | run |",
             "|---|---|---|---|---|---|---|---|"]
    for r, e in enumerate(summary["ranked"], 1):
        m, t = e["config"]["model"], e["config"]["training"]
        extra = ""
        if "soft_physics" in t:
            extra = f"λ={t['soft_physics']['zero_vds']:.2g}"
        if "sobolev" in t:
            extra = f"β={t['sobolev']['weight']:.2g}"
        lines.append(f"| {r} | {e['trial']} | {e['val_log_rmse']:.4f} | {m['hidden']} | "
                     f"{m['activation']} | {t['lr']:.2e} | {extra} | {e['run_id']} |")
    return "\n".join(lines) + "\n"


def main() -> None:
    ap = argparse.ArgumentParser(description="HP random search (validation-only selection)")
    ap.add_argument("template")
    ap.add_argument("--space", default=None, help="YAML/JSON search space (default: plan)")
    ap.add_argument("--out", default=None, help="output folder (default experiments/hp/<model>)")
    ap.add_argument("--trials", type=int, default=None)
    ap.add_argument("--model", default=None, help="model type to tune (overrides the space)")
    ap.add_argument("--epochs", type=int, default=None, help="epochs per trial (smoke tests)")
    args = ap.parse_args()

    space = load_space(args.space)
    if args.trials is not None:
        space["trials"] = args.trials
    if args.model:
        space["model_type"] = args.model
    if args.epochs is not None:
        space["training"] = {**space["training"], "epochs": args.epochs}
    out = args.out or f"experiments/hp/{space['model_type']}"
    summary = run_search(args.template, space, out)
    best = summary["best"]
    print(f"{summary['n_completed']}/{summary['n_trials']} trials done; written to {out}")
    if best:
        print(f"best: trial {best['trial']}  val log-RMSE {best['val_log_rmse']:.4f}  "
              f"{json.dumps(best['config'])}")


if __name__ == "__main__":
    main()
