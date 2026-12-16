"""Ablation study A0-A7 x seeds and table T5 (team plan 13.3, 18.2).

    python -m neuralcompact.experiments.ablation --plan experiments/ablation_plan.yaml \
        --out experiments/ablation
    python -m neuralcompact.experiments.ablation --only A3 A4 --seeds 0 1 --epochs 20   # smoke

Each configuration changes ONE thing relative to the one before it (A0 MLP -> A1 + soft
I(0) -> A2 full soft -> A3 hard I(0) -> A4 + hard symmetry -> A5 + Sobolev; A6/A7 swap the
activation of A4), so the difference between neighbouring rows is the effect of that one
change. Every configuration runs with the same seeds, data, split and metric script.

Resume: ``results.jsonl`` maps (id, seed, config hash) -> run id. Re-running skips finished
pairs, continues interrupted ones from ``last.pt``, and re-runs a pair if its config in the
plan file changed (the hash differs), so stale runs never enter the table.

Table T5 (plus the full T1-T3 tables of ``benchmark.compare`` for the same runs)
    log-RMSE, eps_0, eps_GST    mean +- std over seeds (definitions: benchmark/compare.py)
    dSS                         |SS_model - SS_reference| [mV/dec]
    Conv. [%]                   SPICE testbench runs that converged (n/a if not run)
    vs A0                       Welch t-test p-value and Cohen's d on per-seed log-RMSE.
                                With 5 seeds, p < 0.05 needs a large effect; d says how
                                large (|d| > 0.8 is "large"). Neither is a guarantee: it is
                                5 trainings on one dataset.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any

import numpy as np
import yaml

from neuralcompact import runs
from neuralcompact.benchmark.compare import compare, to_markdown
from neuralcompact.pipeline import execute_run, prepare_run


def load_plan(path: str | Path) -> dict[str, Any]:
    plan = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    ids = [c["id"] for c in plan["configs"]]
    if len(ids) != len(set(ids)):
        raise ValueError(f"duplicate ablation ids in {path}: {ids}")
    return plan


def _merge(*dicts: dict[str, Any]) -> dict[str, Any]:
    """Merge override dicts; nested dicts (physics_weights, soft_physics, ...) merge too."""
    out: dict[str, Any] = {}
    for d in dicts:
        for k, v in (d or {}).items():
            out[k] = _merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) \
                else v
    return out


def overrides(plan: dict[str, Any], cfg: dict[str, Any], seed: int,
              extra_training: dict[str, Any] | None = None) -> tuple[dict, dict]:
    common = plan.get("common", {})
    model = _merge(common.get("model"), cfg.get("model"), {"label": cfg["id"]})
    training = _merge(common.get("training"), cfg.get("training"), extra_training,
                      {"seed": seed})
    return model, training


def config_hash(model: dict[str, Any], training: dict[str, Any]) -> str:
    blob = json.dumps({"model": model, "training": training}, sort_keys=True, default=str)
    return hashlib.sha256(blob.encode()).hexdigest()[:12]


def _read_log(path: Path) -> dict[tuple[str, int, str], dict[str, Any]]:
    last: dict[tuple[str, int, str], dict[str, Any]] = {}
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                e = json.loads(line)
                last[(e["id"], e["seed"], e["hash"])] = e
    return last


def _append(path: Path, entry: dict[str, Any]) -> None:
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(runs._jsonable(entry)) + "\n")


def run_ablation(plan: dict[str, Any], out_dir: str | Path, only: list[str] | None = None,
                 seeds: list[int] | None = None,
                 extra_training: dict[str, Any] | None = None) -> dict[str, Any]:
    """Run missing (config, seed) pairs, then build the tables. Returns the table data."""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    log_path = out / "results.jsonl"
    log = _read_log(log_path)
    template = plan["template"]
    seeds = list(seeds if seeds is not None else plan.get("seeds", [0, 1, 2, 3, 4]))
    configs = [c for c in plan["configs"] if not only or c["id"] in only]

    run_ids: list[str] = []
    for cfg in configs:
        for seed in seeds:
            model, training = overrides(plan, cfg, seed, extra_training)
            key = (cfg["id"], seed, config_hash(model, training))
            prev = log.get(key)
            if prev and prev["status"] in ("completed", "failed"):
                if prev["status"] == "completed":
                    run_ids.append(prev["run_id"])
                continue
            if prev:  # interrupted earlier: continue the same run
                record = runs.get_run(prev["run_id"])
                resume = (runs.runs_dir() / record["id"] / "checkpoints" / "last.pt").is_file()
            else:
                record = prepare_run(template, model_overrides=model, train_overrides=training)
                resume = False
                _append(log_path, {"id": cfg["id"], "seed": seed, "hash": key[2],
                                   "status": "started", "run_id": record["id"]})
            record = execute_run(record, resume=resume)
            _append(log_path, {"id": cfg["id"], "seed": seed, "hash": key[2],
                               "status": record["status"], "run_id": record["id"],
                               "error": record.get("error")})
            if record["status"] == "completed":
                run_ids.append(record["id"])
            elif record["status"] == "timeout":
                return {"status": "timeout", "resume_run": record["id"]}

    if not run_ids:
        raise ValueError("no completed ablation runs to tabulate")
    result = compare(template, run_ids)
    t5 = table_t5(result, [c["id"] for c in configs], plan)
    (out / "compare.json").write_text(json.dumps(runs._jsonable(result), indent=2))
    (out / "t5.json").write_text(json.dumps(runs._jsonable(t5), indent=2))
    md = t5_markdown(t5) + "\n" + to_markdown(result)
    (out / "ablation.md").write_text(md, encoding="utf-8")
    return {"status": "completed", "t5": t5, "markdown": md}


def _effect_vs(ref: np.ndarray, x: np.ndarray) -> dict[str, float | None]:
    """Welch t-test p-value and Cohen's d (pooled sd) of x vs ref; None if undefined."""
    if len(ref) < 2 or len(x) < 2:
        return {"p_value": None, "cohens_d": None}
    from scipy import stats

    pooled = np.sqrt((np.var(ref, ddof=1) + np.var(x, ddof=1)) / 2)
    d = float((np.mean(x) - np.mean(ref)) / pooled) if pooled > 0 else None
    p = float(stats.ttest_ind(x, ref, equal_var=False).pvalue) if pooled > 0 else None
    return {"p_value": p, "cohens_d": d}


def table_t5(result: dict[str, Any], order: list[str], plan: dict[str, Any]) -> dict[str, Any]:
    by_label: dict[str, list[dict[str, Any]]] = {}
    for r in result["runs"]:
        by_label.setdefault(r["label"], []).append(r)
    ref_id = plan.get("reference", order[0])
    ref_log = np.array([r["T1"]["log_rmse_dec"] for r in by_label.get(ref_id, [])])
    questions = {c["id"]: c.get("question", "") for c in plan["configs"]}
    rows = []
    for cid in order:
        rs = by_label.get(cid)
        if not rs:
            continue
        log = np.array([r["T1"]["log_rmse_dec"] for r in rs])
        dss = [abs(r["T3"]["ss_mV_per_dec"]["model"] - r["T3"]["ss_mV_per_dec"]["reference"])
               for r in rs if "ss_mV_per_dec" in r["T3"]]
        spice = [runs.get_run(r["id"]).get("metrics", {}).get("spice", {}).get("status")
                 for r in rs]
        ran = [s for s in spice if s in ("passed", "failed")]
        rows.append({
            "id": cid, "question": questions.get(cid, ""), "n": len(rs),
            "run_ids": [r["id"] for r in rs],
            "log_rmse": _ms(log), "eps_0": _ms([r["T2"]["eps_0"] for r in rs]),
            "eps_gst": _ms([r["T2"]["eps_gst"] for r in rs]), "d_ss": _ms(dss),
            "conv_pct": 100 * sum(s == "passed" for s in ran) / len(ran) if ran else None,
            "vs_reference": None if cid == ref_id else _effect_vs(ref_log, log),
        })
    return {"reference": ref_id, "rows": rows}


def _ms(values) -> dict[str, float] | None:
    v = np.asarray(list(values), dtype=float)
    return {"mean": float(v.mean()), "std": float(v.std()), "n": len(v)} if len(v) else None


def t5_markdown(t5: dict[str, Any]) -> str:
    def cell(s, fmt):
        if s is None:
            return "n/a"
        return fmt % s["mean"] + ("" if s["n"] < 2 else " ± " + fmt % s["std"])

    lines = ["# Ablation (T5)", "",
             (f"Reference for p / d: {t5['reference']} (Welch t-test and Cohen's d on per-seed "
             "log-RMSE; negative d = lower error than the reference)."), "",
             ("| ID | question | seeds | log-RMSE [dec] | ε_0 | ε_GST | ΔSS [mV/dec] | Conv. [%] "
             "| p / d vs ref |"),
             "|---|---|---|---|---|---|---|---|---|"]
    for r in t5["rows"]:
        vs = r["vs_reference"]
        eff = "—" if vs is None else (
            "n/a" if vs["p_value"] is None
            else f"{vs['p_value']:.2g} / {vs['cohens_d']:+.2f}")
        conv = "n/a" if r["conv_pct"] is None else f"{r['conv_pct']:.0f}"
        lines.append(f"| {r['id']} | {r['question']} | {r['n']} | {cell(r['log_rmse'], '%.3f')} "
                     f"| {cell(r['eps_0'], '%.1e')} | {cell(r['eps_gst'], '%.1e')} | "
                     f"{cell(r['d_ss'], '%.2f')} | {conv} | {eff} |")
    return "\n".join(lines) + "\n"


def main() -> None:
    import sys

    ap = argparse.ArgumentParser(description="Ablation A0-A7 x seeds -> table T5")
    ap.add_argument("--plan", default="experiments/ablation_plan.yaml")
    ap.add_argument("--out", default="experiments/ablation")
    ap.add_argument("--only", nargs="+", default=None, help="run only these ids, e.g. A3 A4")
    ap.add_argument("--seeds", nargs="+", type=int, default=None)
    ap.add_argument("--epochs", type=int, default=None, help="override epochs (smoke tests)")
    args = ap.parse_args()

    extra = {"epochs": args.epochs} if args.epochs is not None else None
    res = run_ablation(load_plan(args.plan), args.out, args.only, args.seeds, extra)
    if res["status"] == "timeout":
        print(f"time budget reached; run the same command again to resume {res['resume_run']}")
        return
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    print(t5_markdown(res["t5"]))


if __name__ == "__main__":
    main()
