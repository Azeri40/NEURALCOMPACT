"""Compare finished runs on one test set: team plan tables T1 (accuracy), T2 (physics),
T3 (figures of merit) and inference latency (plan 18.1-18.2, task "compare.py").

    python -m neuralcompact.benchmark.compare finfet --out experiments/compare
    python -m neuralcompact.benchmark.compare finfet --ids RUN1 RUN2 ... --plots

Why re-evaluate instead of reading the stored metrics?
    Every run is scored again from its exported ``model.json`` with *this* code, on the test
    split rebuilt from its own config. So all rows come from one metric script, even for runs
    made before a metric was fixed, and a table can never mix metric versions.
    Runs whose test sets differ (other data source, other split) are refused: a comparison is
    only fair on identical rows.

Groups
    Runs are grouped by ``config.model.label`` if set (e.g. ablation IDs "A3"), else by
    ``config.model.type``. Each table cell is mean +- std over the group's runs (seeds).

Metric definitions (plan 18.1)
    log-RMSE       sqrt(mean (log10 I_hat - log10 I)^2) over test rows with Vds > 0  [dec]
    on-region      Omega_on = {I > 1e-2 * max I} on the test rows
    NRMSE_on       RMSE_on / (max I_on - min I_on)                                    [%]
    MAE_on         mean |I_hat - I| on Omega_on                                       [A]
    max rel. on    max |I_hat - I| / I on Omega_on                                    [%]
    eps_0          max over Vgs of |I_hat(Vgs, 0)| / Ion, Ion = reference Ids(Vdd, Vdd)
    eps_GST        max |I(Vgs, Vds) + I(Vgs - Vds, -Vds)| / max |I| on test rows Vds > 0
    monotonic      % of steps on Id-Vgs sweeps (5 Vds values > 0) where I falls
    kink index     max |d2 gm| / median |d2 gm| on a 1000-point Vgs grid at Vds = Vdd
    physics PASS   every physics check of the template benchmark passed
    latency        wall time of the exported numpy model, batch 1 and batch 10 000 (CPU)
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from collections import defaultdict
from pathlib import Path
from typing import Any

import numpy as np

from neuralcompact import runs
from neuralcompact.inference import numpy_predict
from neuralcompact.physics.checks import gummel_symmetry
from neuralcompact.templates import get_template
from neuralcompact.templates.base import DeviceData
from neuralcompact.training.splits import split_for_training

# Plan order of the model families (others are appended alphabetically)
MODEL_ORDER = ["poly_ridge", "lgbm", "mlp", "pinn_soft", "pcnn_hard", "pcnn_sobolev"]
MODEL_NAMES = {"poly_ridge": "M1a Poly Ridge", "lgbm": "M1b LightGBM", "mlp": "M2 MLP",
               "pinn_soft": "M3 Soft-PINN", "pcnn_hard": "M4 Hard-PCNN",
               "pcnn_sobolev": "M5 Hard-PCNN + Sobolev"}
ON_THRESHOLD_REL = 1e-2


def _test_fingerprint(test: DeviceData) -> str:
    return hashlib.sha256(np.ascontiguousarray(test.X).tobytes()
                          + np.ascontiguousarray(test.Y).tobytes()).hexdigest()[:16]


def _latency(predict, n_in: int, rng: np.random.Generator) -> dict[str, float]:
    """Median wall time [s] of one call with batch 1 and with batch 10 000."""
    out = {}
    for n, reps in ((1, 200), (10_000, 5)):
        X = rng.uniform(0.0, 0.8, size=(n, n_in))
        predict(X)  # warm-up (imports, caches)
        times = []
        for _ in range(reps):
            t0 = time.perf_counter()
            predict(X)
            times.append(time.perf_counter() - t0)
        out[f"batch_{n}_s"] = float(np.median(times))
    return out


def evaluate_run(record: dict[str, Any], params: dict[str, Any], tpl, data: DeviceData,
                 test: DeviceData, names: tuple[str, str, str] = ("ids", "vgs", "vds"),
                 latency: bool = True) -> dict[str, Any]:
    """All T1/T2/T3 numbers of one run on ``test`` (``data`` = the full dataset)."""
    cur, vgs, vds = names
    j, i_g, i_d = tpl.outputs.index(cur), tpl.inputs.index(vgs), tpl.inputs.index(vds)
    predict = numpy_predict(params)
    b = tpl.spec.get("benchmark", {})

    # ---- T1 accuracy ---------------------------------------------------------------------
    ref = test.col(cur)
    pred = predict(test.X)[:, j]
    pos = test.col(vds) > 0
    log_rmse = float(np.sqrt(np.mean(
        (np.log10(np.maximum(np.abs(pred[pos]), 1e-30)) - np.log10(np.abs(ref[pos]))) ** 2)))
    on = np.abs(ref) > ON_THRESHOLD_REL * np.abs(ref).max()
    err_on = pred[on] - ref[on]
    t1 = {"log_rmse_dec": log_rmse,
          "nrmse_on_pct": 100 * float(np.sqrt(np.mean(err_on ** 2)) / np.ptp(ref[on])),
          "mae_on_A": float(np.mean(np.abs(err_on))),
          "max_rel_on_pct": 100 * float(np.max(np.abs(err_on) / np.abs(ref[on])))}

    # ---- T2 physical consistency --------------------------------------------------------
    report = tpl.benchmark(predict, data)
    foms = report["figures_of_merit"]
    ion = abs(float(foms["ion_A"]["reference"])) if "ion_A" in foms else float(np.abs(ref).max())
    vg = np.linspace(data.col(vgs).min(), data.col(vgs).max(), 400)

    def sweep(vg_values, vd_value):
        X = np.zeros((len(vg_values), len(tpl.inputs)))
        X[:, i_g], X[:, i_d] = vg_values, vd_value
        return predict(X)[:, j]

    eps0 = float(np.max(np.abs(sweep(vg, 0.0))) / ion)
    gst = gummel_symmetry(predict, test.X[pos], i_g, i_d, j)["value"]
    falls = []
    for vd_value in np.linspace(0, data.col(vds).max(), 6)[1:]:
        i = sweep(vg, vd_value)
        falls.append(np.mean(np.diff(i) < -1e-9 * np.abs(i).max()))
    vdd = float(b.get("vdd", data.col(vds).max()))
    vg_fine = np.linspace(vg[0], vg[-1], 1000)
    d2 = np.abs(np.diff(np.gradient(sweep(vg_fine, vdd), vg_fine), 2))
    med = float(np.median(d2))
    kink = float(d2.max() / med) if med > 0 else float("inf")
    t2 = {"eps_0": eps0, "eps_gst": float(gst), "monotonic_viol_pct": 100 * float(np.mean(falls)),
          "kink_index": kink,
          "physics_pass": all(bool(c.get("passed")) for c in report["physics"]),
          "physics_failed": [c.get("check", c.get("name")) + (f"({c['along']})" if "along" in c
                                                              else "")
                             for c in report["physics"] if not c.get("passed")]}

    t3 = {k: {"reference": v["reference"], "model": v["model"]} for k, v in foms.items()}
    row = {"id": record["id"], "model_type": record["config"]["model"].get("type", "mlp"),
           "label": record["config"]["model"].get("label"),
           "seed": record["config"]["training"].get("seed"),
           "train_seconds": (record.get("training") or {}).get("train_seconds"),
           "n_params": (record.get("training") or {}).get("n_params"),
           "T1": t1, "T2": t2, "T3": t3}
    if latency:
        row["latency"] = _latency(predict, len(tpl.inputs), np.random.default_rng(0))
    return row


def compare(template: str, run_ids: list[str] | None = None, latency: bool = True
            ) -> dict[str, Any]:
    """Re-evaluate completed runs of ``template`` and group them. See the module docstring."""
    tpl = get_template(template)
    if run_ids:
        records = [runs.get_run(r) for r in run_ids]
    else:
        records = [json.loads(p.read_text()) for p in sorted(runs.runs_dir().glob("*/run.json"))]
        records = [r for r in records if r.get("template") == template]
    records = [r for r in records if r.get("status") == "completed"]
    if not records:
        raise ValueError(f"no completed '{template}' runs to compare")

    cache: dict[str, tuple[DeviceData, DeviceData]] = {}
    rows, fingerprints = [], set()
    for rec in records:
        cfg = rec["config"]
        key = json.dumps([cfg["data_source"], cfg["data_options"],
                          cfg["training"].get("split"), cfg["training"].get("val_fraction"),
                          cfg["training"].get("seed")], sort_keys=True, default=str)
        if key not in cache:
            data = tpl.load_data(cfg["data_source"], **cfg["data_options"])
            _, _, test, _ = split_for_training(data, cfg["training"])
            if test is None:
                raise ValueError(f"run {rec['id']} has no held-out test split; "
                                 "use a curve_holdout split")
            cache[key] = (data, test)
        data, test = cache[key]
        fingerprints.add(_test_fingerprint(test))
        params = json.loads((runs.runs_dir() / rec["id"] / "model.json").read_text())
        pcnn = cfg["model"].get("pcnn", {})
        names = (pcnn.get("current_output", "ids"), pcnn.get("vgs", "vgs"), pcnn.get("vds", "vds"))
        rows.append(evaluate_run(rec, params, tpl, data, test, names, latency))
    if len(fingerprints) > 1:
        raise ValueError("the selected runs were tested on different rows (data source or "
                         "split differ); compare runs that share one test set")

    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in rows:
        groups[r["label"] or r["model_type"]].append(r)
    order = [g for g in MODEL_ORDER if g in groups] + sorted(g for g in groups
                                                            if g not in MODEL_ORDER)
    return {"template": template, "test_fingerprint": fingerprints.pop(),
            "n_test": len(next(iter(cache.values()))[1].X),
            "groups": {g: _aggregate(groups[g]) for g in order}, "runs": rows}


def _aggregate(rows: list[dict[str, Any]]) -> dict[str, Any]:
    def stats(values):
        v = np.asarray([x for x in values if x is not None], dtype=float)
        return {"mean": float(np.mean(v)), "std": float(np.std(v)), "n": len(v)} \
            if len(v) else None

    out: dict[str, Any] = {"run_ids": [r["id"] for r in rows], "n_runs": len(rows)}
    for table in ("T1", "T2"):
        out[table] = {k: stats([r[table][k] for r in rows])
                      for k, v in rows[0][table].items() if isinstance(v, (int, float))
                      and not isinstance(v, bool)}
    out["T2"]["physics_pass_runs"] = sum(r["T2"]["physics_pass"] for r in rows)
    out["T2"]["physics_failed"] = sorted({f for r in rows for f in r["T2"]["physics_failed"]})
    out["T3"] = {k: {"reference": rows[0]["T3"][k]["reference"],
                     "model": stats([r["T3"][k]["model"] for r in rows])}
                 for k in rows[0]["T3"]}
    out["train_seconds"] = stats([r["train_seconds"] for r in rows])
    out["n_params"] = rows[0]["n_params"]
    if "latency" in rows[0]:
        out["latency"] = {k: stats([r["latency"][k] for r in rows]) for k in rows[0]["latency"]}
    return out


# ----------------------------------------------------------------------------- report
def _cell(s: dict[str, float] | None, fmt: str) -> str:
    if s is None or not np.isfinite(s["mean"]):
        return "n/a"
    return (fmt % s["mean"]) + ("" if s["n"] < 2 else " ± " + fmt % s["std"])


def to_markdown(result: dict[str, Any]) -> str:
    """The plan's tables T1, T2, T3 and a latency/cost table, as Markdown."""
    g = result["groups"]
    name = lambda k: MODEL_NAMES.get(k, k)
    lines = [f"# Model comparison: {result['template']}",
             "",
             (f"Test set: {result['n_test']} rows, held-out curves (fingerprint "
             f"`{result['test_fingerprint']}`). Mean ± std over runs (seeds). Generated by "
             "`neuralcompact.benchmark.compare`; definitions in its docstring."),
             "",
             "## T1 — Accuracy",
             "",
             "| Model | runs | log-RMSE [dec] | NRMSE_on [%] | MAE_on [A] | Max rel. err on [%] |",
             "|---|---|---|---|---|---|"]
    for k, v in g.items():
        t = v["T1"]
        lines.append(f"| {name(k)} | {v['n_runs']} | {_cell(t['log_rmse_dec'], '%.3f')} | "
                     f"{_cell(t['nrmse_on_pct'], '%.2f')} | {_cell(t['mae_on_A'], '%.2e')} | "
                     f"{_cell(t['max_rel_on_pct'], '%.1f')} |")
    lines += ["", "## T2 — Physical consistency", "",
              "| Model | ε_0 | ε_GST | Monotonicity viol. [%] | Kink index | Physics PASS | Failed checks |",
              "|---|---|---|---|---|---|---|"]
    for k, v in g.items():
        t = v["T2"]
        lines.append(f"| {name(k)} | {_cell(t['eps_0'], '%.1e')} | {_cell(t['eps_gst'], '%.1e')} | "
                     f"{_cell(t['monotonic_viol_pct'], '%.1f')} | {_cell(t['kink_index'], '%.3g')} | "
                     f"{t['physics_pass_runs']}/{v['n_runs']} | "
                     f"{', '.join(t['physics_failed']) or '—'} |")
    keys = list(next(iter(g.values()))["T3"])
    lines += ["", "## T3 — Figures of merit", "",
              "| FoM | Reference | " + " | ".join(name(k) for k in g) + " |",
              "|---|---|" + "---|" * len(g)]
    for f in keys:
        ref = next(iter(g.values()))["T3"][f]["reference"]
        lines.append(f"| {f} | {ref:.4g} | " + " | ".join(
            _cell(v["T3"][f]["model"], "%.4g") for v in g.values()) + " |")
    lines += ["", "## Cost", "",
              "| Model | parameters | train time [s] | latency batch 1 [ms] | latency batch 10k [ms] |",
              "|---|---|---|---|---|"]
    for k, v in g.items():
        lat = v.get("latency") or {}
        ms = lambda s: None if s is None else {**s, "mean": 1e3 * s["mean"], "std": 1e3 * s["std"]}
        lines.append(f"| {name(k)} | {v['n_params']} | {_cell(v['train_seconds'], '%.0f')} | "
                     f"{_cell(ms(lat.get('batch_1_s')), '%.3f')} | "
                     f"{_cell(ms(lat.get('batch_10000_s')), '%.1f')} |")
    lines += ["", "Run ids:", ""] + [f"- {name(k)}: {', '.join(v['run_ids'])}"
                                     for k, v in g.items()]
    return "\n".join(lines) + "\n"


def plot(result: dict[str, Any], out_dir: Path) -> Path:
    """Transfer (log) and output curves: reference vs the first run of every group."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    tpl = get_template(result["template"])
    first = {k: v["run_ids"][0] for k, v in result["groups"].items()}
    rec = runs.get_run(next(iter(first.values())))
    data = tpl.load_data(rec["config"]["data_source"], **rec["config"]["data_options"])
    _, _, test, _ = split_for_training(data, rec["config"]["training"])
    vg_t = np.unique(test.col("vgs"))
    vg_curve = vg_t[np.argmin(np.abs(vg_t - 0.8 * vg_t.max()))]  # a held-out high-Vgs curve
    vd_max = data.col("vds").max()
    j = tpl.outputs.index("ids")

    fig, (a1, a2) = plt.subplots(1, 2, figsize=(11, 4.2))
    near = np.isclose(data.col("vds"), vd_max)
    a1.semilogy(data.col("vgs")[near], np.abs(data.col("ids")[near]), "k.", label="reference")
    cv = np.isclose(test.col("vgs"), vg_curve)
    a2.plot(test.col("vds")[cv], test.col("ids")[cv], "k.", label=f"reference (test, Vgs={vg_curve:.2f})")
    vg = np.linspace(data.col("vgs").min(), data.col("vgs").max(), 300)
    vd = np.linspace(0, vd_max, 200)
    for k, run_id in first.items():
        p = numpy_predict(json.loads((runs.runs_dir() / run_id / "model.json").read_text()))
        a1.semilogy(vg, np.abs(p(np.stack([vg, np.full_like(vg, vd_max)], 1))[:, j]),
                    label=MODEL_NAMES.get(k, k))
        a2.plot(vd, p(np.stack([np.full_like(vd, vg_curve), vd], 1))[:, j],
                label=MODEL_NAMES.get(k, k))
    a1.set(xlabel="Vgs [V]", ylabel="|Ids| [A]", title=f"Transfer curve, Vds = {vd_max:g} V")
    a2.set(xlabel="Vds [V]", ylabel="Ids [A]", title="Output curve (held-out Vgs)")
    a1.legend(fontsize=7)
    a2.legend(fontsize=7)
    fig.tight_layout()
    path = out_dir / "curves.png"
    fig.savefig(path, dpi=130)
    plt.close(fig)
    return path


def main() -> None:
    ap = argparse.ArgumentParser(description="Compare runs on one test set (plan T1/T2/T3)")
    ap.add_argument("template")
    ap.add_argument("--ids", nargs="+", default=None, help="run ids (default: all completed)")
    ap.add_argument("--out", default="experiments/compare", help="output folder")
    ap.add_argument("--no-latency", action="store_true", help="skip latency timing")
    ap.add_argument("--plots", action="store_true", help="also write curves.png (matplotlib)")
    args = ap.parse_args()

    result = compare(args.template, args.ids, latency=not args.no_latency)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "compare.json").write_text(json.dumps(runs._jsonable(result), indent=2))
    md = to_markdown(result)
    (out / "compare.md").write_text(md, encoding="utf-8")
    if args.plots:
        plot(result, out)
    if hasattr(sys.stdout, "reconfigure"):  # Windows consoles default to cp1252 (no Greek)
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    print(md)


if __name__ == "__main__":
    main()
