"""DEVELOPMENT / TEST FIXTURE generator.

Creates a self-contained fake team directory (runs/, device_templates/,
slurm/jobs.db) in a directory you choose, for automated tests and for the
``--dev`` demo mode. **Nothing here is a research result.** Every run id starts
with ``_fixture-``, every meta.json has ``"fixture": true``, and the curves come
from a simple analytic toy function (an EKV-like expression in the spirit of
Tural's planned ``physics/analytic_ekv.py``), not from ngspice or a trained model.

Never point this at the team's real ``runs/`` directory.
"""

from __future__ import annotations

import csv
import json
import math
import sqlite3
from pathlib import Path

FIXTURE_NOTE = "DEVELOPMENT / TEST FIXTURE — synthetic values, not a research result"

COMPLETED = "_fixture-finfet_n-pcnn_hard-20261201-120000-aaaaaaa"
COMPLETED_MLP = "_fixture-finfet_n-mlp-20261202-090000-bbbbbbb"
RUNNING = "_fixture-finfet_n-pcnn_hard-20261214-101500-ccccccc"
RRAM = "_fixture-rram_qs-pcnn_hard-20261205-080000-ddddddd"
FAILED = "_fixture-finfet_n-mlp-20261203-110000-eeeeeee"
ALL_RUNS = (COMPLETED, COMPLETED_MLP, RUNNING, RRAM, FAILED)


def _toy_current(vgs: float, vds: float, vth: float = 0.3, n: float = 1.3) -> float:
    """EKV-like symmetric toy current [A]: zero at Vds=0, smooth, monotonic in Vgs."""
    vt = 0.02585
    i_s = 1e-6
    vp = (vgs - vth) / n

    def f(v: float) -> float:
        return math.log1p(math.exp(v / (2 * vt))) ** 2

    return i_s * (f(vp) - f(vp - vds / n))


def _write_json(path: Path, data: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")


def _write_config(run: Path, template: str, model: str, epochs: int, seed: int) -> None:
    run.mkdir(parents=True, exist_ok=True)
    (run / "config.yaml").write_text(
        "# " + FIXTURE_NOTE + "\n"
        f"template: {template}\nmodel: {model}\n"
        "sweep:\n  vgs: [0.0, 0.8, 0.01]\n  vds: [0.0, 0.8, 0.02]\n  temperature_c: [25.0]\n"
        "split: curve_holdout\nhidden: [64, 64, 64]\nactivation: tanh\nlr: 0.001\n"
        f"epochs: {epochs}\nseed: {seed}\nmax_gpu_minutes: 60\n",
        encoding="utf-8",
    )


def _write_metrics(run: Path, epochs: int, *, partial_last_line: bool = False, scale: float = 1.0) -> None:
    lines = []
    for epoch in range(1, epochs + 1):
        train = scale * (0.5 * math.exp(-epoch / 60) + 0.002)
        val = train * 1.15
        lines.append(json.dumps({"epoch": epoch, "train_loss": train, "val_loss": val, "lr": 1e-3}))
    text = "\n".join(lines) + "\n"
    if partial_last_line:
        text += '{"epoch": ' + str(epochs + 1) + ', "train_lo'  # simulates a write in progress
    (run / "metrics.jsonl").write_text(text, encoding="utf-8")


def _write_curves(run: Path, error: float) -> None:
    (run / "curves").mkdir(parents=True, exist_ok=True)
    with open(run / "curves" / "iv_transfer.csv", "w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["vgs", "vds", "i_ref", "i_pred"])
        for vds in (0.05, 0.7):
            for k in range(81):
                vgs = k * 0.01
                ref = _toy_current(vgs, vds)
                writer.writerow([f"{vgs:.3f}", vds, f"{ref:.6e}", f"{ref * (1 + error * math.sin(9 * vgs)):.6e}"])
    with open(run / "curves" / "iv_output.csv", "w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["vgs", "vds", "i_ref", "i_pred"])
        for vgs in (0.4, 0.55, 0.7):
            for k in range(41):
                vds = k * 0.02
                ref = _toy_current(vgs, vds)
                writer.writerow([vgs, f"{vds:.3f}", f"{ref:.6e}", f"{ref * (1 + error * math.cos(5 * vds)):.6e}"])


def _write_spice(run: Path) -> None:
    spice = run / "spice"
    spice.mkdir(parents=True, exist_ok=True)
    with open(spice / "dc.csv", "w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["vgs", "vds", "id"])
        for k in range(81):
            writer.writerow([f"{k * 0.01:.3f}", 0.05, f"{_toy_current(k * 0.01, 0.05):.6e}"])
    with open(spice / "inverter.csv", "w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["vin", "vout"])
        for k in range(71):
            vin = k * 0.01
            writer.writerow([f"{vin:.3f}", f"{0.7 / (1 + math.exp((vin - 0.35) / 0.03)):.6f}"])
    with open(spice / "ro11.csv", "w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["time", "v_out"])
        for k in range(200):
            t = k * 1e-12
            writer.writerow([f"{t:.3e}", f"{0.35 + 0.35 * math.sin(2 * math.pi * t / 40e-12):.6f}"])
    _write_json(
        spice / "spice_report.json",
        {
            "note": FIXTURE_NOTE,
            "circuits": [
                {"circuit": "dc", "model": "bsim_cmg", "convergence_rate": 1.0, "median_runtime_s": 0.21, "iqr_runtime_s": 0.01, "n_repeats": 10},
                {"circuit": "dc", "model": "nn", "convergence_rate": 1.0, "median_runtime_s": 0.09, "iqr_runtime_s": 0.01, "n_repeats": 10},
                {"circuit": "inverter", "model": "bsim_cmg", "convergence_rate": 1.0, "median_runtime_s": 0.30, "n_repeats": 10},
                {"circuit": "inverter", "model": "nn", "convergence_rate": 0.98, "median_runtime_s": 0.14, "n_repeats": 10, "n_scenarios": 50},
                {"circuit": "ro11", "model": "bsim_cmg", "convergence_rate": 1.0, "median_runtime_s": 1.7, "n_repeats": 10},
                {"circuit": "ro11", "model": "nn", "convergence_rate": 0.96, "median_runtime_s": 0.8, "n_repeats": 10, "n_scenarios": 50},
            ],
        },
    )


def _write_png(path: Path, epochs: int) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    path.parent.mkdir(parents=True, exist_ok=True)
    fig, ax = plt.subplots(figsize=(4, 3), dpi=80)
    xs = list(range(1, epochs + 1))
    ax.semilogy(xs, [0.5 * math.exp(-e / 60) + 0.002 for e in xs])
    ax.set_title("DEVELOPMENT FIXTURE", fontsize=9)
    ax.set_xlabel("epoch")
    ax.set_ylabel("loss")
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)


def _completed_finfet(root: Path, run_id: str, model: str, *, error: float, dataset: str, protocol: str, seed: int, with_trace: bool) -> None:
    run = root / run_id
    _write_config(run, "finfet_n", model, epochs=300, seed=seed)
    _write_json(
        run / "meta.json",
        {
            "fixture": True, "note": FIXTURE_NOTE, "status": "completed", "template": "finfet_n", "model": model,
            "git_sha": "0000000fixture", "data_hash": dataset, "env_lock_hash": "fixture", "seed": seed,
            "slurm_job_id": "900001" if model == "pcnn_hard" else "900002", "owner": "pi",
            "start": "2026-12-01T12:00:00+00:00", "end": "2026-12-01T12:41:30+00:00",
        },
    )
    _write_metrics(run, 300, scale=1.0 if model == "pcnn_hard" else 1.6)
    _write_json(
        run / "physics_report.json",
        {
            "note": FIXTURE_NOTE,
            "overall_pass": model == "pcnn_hard",
            "checks": [
                {"name": "zero_current", "value": 0.0 if model == "pcnn_hard" else 3.2e-9, "tolerance": 1e-15, "unit": "A", "passed": model == "pcnn_hard"},
                {"name": "gummel_symmetry", "value": 2e-12 if model == "pcnn_hard" else 4e-3, "tolerance": 1e-9, "passed": model == "pcnn_hard"},
                {"name": "monotonicity", "value": 0.0, "tolerance": 0.0, "unit": "%", "passed": True},
                {"name": "smoothness", "value": 3.1, "tolerance": 10.0, "passed": True},
                {"name": "passivity", "value": 0.0, "tolerance": 0.0, "passed": True},
                {"name": "charge_conservation", "applicable": False, "explanation": "No charge model in P0 (I–V only)."},
            ],
        },
    )
    _write_json(
        run / "benchmark.json",
        {
            "note": FIXTURE_NOTE, "device_family": "finfet", "reference_model": "BSIM-CMG (fixture)",
            "dataset_hash": dataset, "eval_protocol": protocol,
            "metrics": {"mae": 2.1e-7 * (1 + error), "rmse": 3.4e-7 * (1 + error), "nrmse": 0.012 + error / 10,
                        "log_rmse": 0.031 + error, "max_rel_error": 0.048 + error},
            "fom": {
                "vth_lin": {"predicted": 0.302, "reference": 0.300, "unit": "V"},
                "vth_sat": {"predicted": 0.281, "reference": 0.279, "unit": "V"},
                "ss": {"predicted": 66.9, "reference": 66.4, "unit": "mV/dec"},
                "dibl": {"predicted": 31.5, "reference": 30.8, "unit": "mV/V"},
                "ion": {"predicted": 4.1e-5, "reference": 4.0e-5, "unit": "A"},
                "ioff": {"predicted": 1.1e-10, "reference": 1.0e-10, "unit": "A"},
                "ion_ioff": {"predicted": 3.7e5, "reference": 4.0e5},
            },
            "latency": {"batch1_ms": 0.21, "batch10000_ms": 3.9},
        },
    )
    _write_curves(run, error)
    _write_png(run / "figures" / "loss.png", 300)
    (run / "reproduce.sh").write_text("#!/bin/bash\n# " + FIXTURE_NOTE + "\necho fixture\n", encoding="utf-8")
    (run / "checkpoints").mkdir(exist_ok=True)
    (run / "checkpoints" / "best.pt").write_bytes(b"FIXTURE - not a checkpoint")
    if model == "pcnn_hard":
        (run / "export").mkdir(exist_ok=True)
        (run / "export" / "model.va").write_text(
            "// " + FIXTURE_NOTE + "\n// Placeholder file for UI tests. This is NOT an exported CompactAI model.\n",
            encoding="utf-8",
        )
        _write_json(
            run / "export" / "export_report.json",
            {"note": FIXTURE_NOTE, "openvaf_version": "fixture", "weights_sha256": "fixture",
             "equivalence": {"max_rel_error": 3e-7, "n_points": 2000, "passed": True}, "warnings": []},
        )
        _write_spice(run)
    if with_trace:
        trace = [
            {"step": 1, "tool": "list_device_templates", "arguments": {}, "status": "ok", "timestamp": "2026-12-01T11:58:00+00:00",
             "observation": [{"id": "finfet_n", "status": "available"}]},
            {"step": 2, "tool": "validate_experiment_config", "arguments": {"template": "finfet_n", "model": model}, "status": "ok",
             "timestamp": "2026-12-01T11:58:20+00:00", "observation": {"valid": True}},
            {"step": 3, "tool": "submit_training_job", "arguments": {"validation_token": "val-0123456789abcdef"}, "status": "ok",
             "timestamp": "2026-12-01T11:58:40+00:00", "observation": {"job_id": "900001", "run_id": run_id}},
            {"type": "answer", "answer": f"[FIXTURE] Training submitted as run {run_id}.", "timestamp": "2026-12-01T12:41:40+00:00"},
        ]
        (run / "agent_trace.jsonl").write_text("\n".join(json.dumps(t) for t in trace) + "\n", encoding="utf-8")


def make_runs(runs_dir: Path) -> list[str]:
    runs_dir.mkdir(parents=True, exist_ok=True)
    _completed_finfet(runs_dir, COMPLETED, "pcnn_hard", error=0.0, dataset="fixture-ds-1", protocol="test_B", seed=0, with_trace=True)
    _completed_finfet(runs_dir, COMPLETED_MLP, "mlp", error=0.02, dataset="fixture-ds-2", protocol="val", seed=1, with_trace=False)

    running = runs_dir / RUNNING
    _write_config(running, "finfet_n", "pcnn_hard", epochs=400, seed=2)
    _write_json(running / "meta.json", {"fixture": True, "note": FIXTURE_NOTE, "status": "running", "owner": "ah",
                                        "start": "2026-12-14T10:15:00+00:00", "slurm_job_id": "900003"})
    _write_metrics(running, 120, partial_last_line=True)

    rram = runs_dir / RRAM
    _write_config(rram, "rram_quasistatic", "pcnn_hard", epochs=200, seed=0)
    _write_json(rram / "meta.json", {"fixture": True, "note": FIXTURE_NOTE, "status": "completed", "template": "rram_qs",
                                     "start": "2026-12-05T08:00:00+00:00", "end": "2026-12-05T08:20:00+00:00"})
    _write_metrics(rram, 200)
    _write_json(rram / "benchmark.json", {"note": FIXTURE_NOTE, "device_family": "rram", "metrics": {"log_rmse": 0.05},
                                          "fom": {"r_lrs": {"predicted": 10100.0, "reference": 10000.0, "unit": "Ω"}}})

    failed = runs_dir / FAILED
    _write_config(failed, "finfet_n", "mlp", epochs=4000, seed=3)
    _write_json(failed / "meta.json", {"fixture": True, "note": FIXTURE_NOTE, "status": "failed",
                                       "start": "2026-12-03T11:00:00+00:00", "end": "2026-12-03T11:02:00+00:00"})
    (failed / "benchmark.json").write_text('{"metrics": {"mae": 1.0', encoding="utf-8")  # corrupt on purpose
    return list(ALL_RUNS)


def make_templates(templates_dir: Path) -> None:
    finfet = templates_dir / "finfet_n"
    finfet.mkdir(parents=True, exist_ok=True)
    (finfet / "template.yaml").write_text(
        "# " + FIXTURE_NOTE + "\n"
        "device: n-FinFET\nname: n-type FinFET (fixture)\nstatus: available\n"
        "description: Fixture template for UI tests.\n"
        "inputs: [Vgs, Vds, L_nm, NFIN]\noutputs: [Ids]\n"
        "constraints: [zero_current, gummel_symmetry, passivity, monotonicity, smoothness]\n"
        "models: [poly_ridge, mlp, pinn_soft, pcnn_hard, pcnn_sobolev]\n"
        "sweep: {vgs: [0.0, 0.8, 0.01], vds: [0.0, 0.8, 0.02]}\n"
        "data_source: ngspice + BSIM-CMG (fixture text)\nfom: [vth_lin, vth_sat, ss, dibl, ion, ioff]\n",
        encoding="utf-8",
    )
    (finfet / "TEMPLATE_CARD.md").write_text("# finfet_n (fixture)\n\n" + FIXTURE_NOTE + "\n", encoding="utf-8")
    rram = templates_dir / "rram_qs"
    rram.mkdir(parents=True, exist_ok=True)
    (rram / "template.yaml").write_text(
        "device: RRAM\nname: RRAM quasi-static (fixture)\nstatus: planned\ninputs: [V, gap]\noutputs: [I]\n"
        "constraints: [zero_current, passivity, smoothness]\n",
        encoding="utf-8",
    )
    broken = templates_dir / "broken_tpl"
    broken.mkdir(parents=True, exist_ok=True)
    (broken / "template.yaml").write_text("device: [unclosed\n", encoding="utf-8")


def make_jobs_db(db_path: Path) -> None:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    if db_path.exists():
        db_path.unlink()
    conn = sqlite3.connect(db_path)
    conn.execute(
        "CREATE TABLE jobs (jobid TEXT PRIMARY KEY, run_id TEXT, job_name TEXT, owner TEXT, state TEXT, reason TEXT, "
        "slice TEXT, cpus INTEGER, mem TEXT, time_limit TEXT, submitted_at TEXT, started_at TEXT, ended_at TEXT)"
    )
    rows = [
        ("900001", COMPLETED, "pi-pcnn-train", "pi", "COMPLETED", None, "2g.20gb", 4, "16G", "02:00:00",
         "2026-12-01T11:58:40+00:00", "2026-12-01T12:00:00+00:00", "2026-12-01T12:41:30+00:00"),
        ("900003", RUNNING, "ah-pcnn-demo", "ah", "RUNNING", None, "2g.20gb", 4, "16G", "01:00:00",
         "2026-12-14T10:14:00+00:00", "2026-12-14T10:15:00+00:00", None),
        ("900004", None, "pi-hp-sweep01", "pi", "PENDING", "AssocGrpGRES", "2g.20gb", 4, "16G", "06:00:00",
         "2026-12-14T10:20:00+00:00", None, None),
        ("900005", FAILED, "pi-mlp-train", "pi", "FAILED", None, "2g.20gb", 4, "16G", "02:00:00",
         "2026-12-03T10:59:00+00:00", "2026-12-03T11:00:00+00:00", "2026-12-03T11:02:00+00:00"),
        ("900006", None, "rs-llm-serve", "rs", "TIMEOUT", None, "1g.20gb", 4, "16G", "00:30:00",
         "2026-12-10T09:00:00+00:00", "2026-12-10T09:01:00+00:00", "2026-12-10T09:31:00+00:00"),
    ]
    conn.executemany("INSERT INTO jobs VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)", rows)
    conn.commit()
    conn.close()


def make_dev_environment(team_dir: Path) -> dict[str, Path]:
    """Create runs/, device_templates/, slurm/jobs.db and agent/{inbox,outbox} under ``team_dir``."""
    team_dir = Path(team_dir)
    make_runs(team_dir / "runs")
    make_templates(team_dir / "device_templates")
    make_jobs_db(team_dir / "slurm" / "jobs.db")
    for sub in ("inbox", "outbox"):
        (team_dir / "agent" / sub).mkdir(parents=True, exist_ok=True)
    (team_dir / "README_FIXTURE.txt").write_text(FIXTURE_NOTE + "\n", encoding="utf-8")
    return {
        "team_dir": team_dir,
        "runs_dir": team_dir / "runs",
        "templates_dir": team_dir / "device_templates",
        "jobs_db": team_dir / "slurm" / "jobs.db",
    }
