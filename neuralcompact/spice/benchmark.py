"""SPICE speed and convergence benchmark: exported neural model vs BSIM-CMG in ngspice.

Both device models run the *same* circuits with the *same* options on the same machine; only
the transistor line differs. Circuits (plan, P0): DC Id-Vg (Vd = 0.05 and 0.7 V), DC Id-Vd
(5 Vg values), resistive-load inverter (DC transfer + transient), 11- and 21-stage ring
oscillators of resistive-load inverters.

Each (model, circuit) pair runs ``1 + repeats`` times. Run 0 is the cold run (first load of the
.osdi library) and is reported on its own; the median and IQR come from the other runs.
Time = ngspice's own "Total analysis time" (rusage) and the Python wall time of the whole
ngspice process. A run converged when ngspice exits cleanly, prints no convergence error and
its output has no NaN.

Usage::

    python -m neuralcompact.spice.benchmark --run runs/<run_id> \\
        --bsimcmg-osdi .../bsimcmg.osdi --card .../7nm_TT_160803.pm --repeats 10
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import re
import subprocess
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np

from neuralcompact.spice.convergence import _tool, compile_osdi

VDD = 0.7
RLOAD, CLOAD = "20k", "1f"  # same load as device_templates/finfet/netlists/tb_inverter.cir
_FAIL = re.compile(r"(?i)(timestep too small|no convergence|singular matrix|error)")


def asap7_to_ngspice(pm_text: str, flavor: str = "nmos_rvt", overrides: dict | None = None,
                     name: str = "nfet") -> str:
    """Take one `.model` block of the ASAP7 HSPICE card and rewrite it for ngspice + OSDI.

    HSPICE selects BSIM-CMG with `nmos level=72`; in ngspice the model is the compiled
    Verilog-A module `bsimcmg_va`, with `type=1` for n-channel.
    """
    m = re.search(rf"^\.model\s+{flavor}\s+([np])mos\s+level\s*=\s*72\b(.*?)(?=^\.model|\Z)",
                  pm_text, re.DOTALL | re.MULTILINE | re.IGNORECASE)
    if not m:
        raise ValueError(f"no BSIM-CMG (level=72) model '{flavor}' in the card")
    body = m.group(2)
    for key, val in (overrides or {}).items():
        body, n = re.subn(rf"(?<![\w.]){key}\s*=\s*[^\s]+", f"{key} = {val:.10g}", body,
                          flags=re.IGNORECASE)
        if n != 1:
            raise ValueError(f"parameter '{key}' found {n} times in '{flavor}', expected once")
    return f".model {name} bsimcmg_va type={1 if m.group(1).lower() == 'n' else -1}{body}".rstrip()


def _ring(stages: int, dev, vdd: float = VDD) -> list[str]:
    lines = [f"vdd vdd 0 {vdd}"]
    for k in range(1, stages + 1):
        prev = stages if k == 1 else k - 1
        lines += [f"rl{k} vdd s{k} {RLOAD}", f"cl{k} s{k} 0 {CLOAD}", dev(k, f"s{k}", f"s{prev}", "0")]
    # Unequal start values so the ring cannot sit at its (unstable) all-equal balance point.
    lines.append(f".ic v(s1)=0 v(s2)={vdd}")
    return lines


def circuits(dev, vdd: float = VDD) -> dict[str, tuple[list[str], str, str]]:
    """name -> (netlist lines, analysis command, vectors to write). ``dev(k, d, g, s)`` returns
    the transistor line, so both models get identical circuits."""
    inv = [f"vdd vdd 0 {vdd}", f"rl vdd out {RLOAD}", f"cl out 0 {CLOAD}", dev(1, "out", "in", "0")]
    return {
        "dc_id_vg": (["vd d 0 0.05", "vg g 0 0", dev(1, "d", "g", "0")],
                     f"dc vg 0 {vdd} 0.005 vd 0.05 {vdd} {vdd - 0.05:g}", "i(vd)"),
        "dc_id_vd": (["vd d 0 0", "vg g 0 0", dev(1, "d", "g", "0")],
                     f"dc vd 0 {vdd} 0.005 vg 0.3 {vdd} 0.1", "i(vd)"),
        "inverter_dc": ([*inv, "vin in 0 0"], f"dc vin 0 {vdd} 0.001", "v(out)"),
        "inverter_tran": ([*inv, f"vin in 0 pulse(0 {vdd} 1n 20p 20p 1n 2n)"], "tran 1p 10n", "v(out)"),
        "ring_osc_11": (_ring(11, dev, vdd), "tran 1p 10n", "v(s1)"),
        "ring_osc_21": (_ring(21, dev, vdd), "tran 1p 10n", "v(s1)"),
    }


def netlist(model_lines: list[str], body: list[str], analysis: str, vecs: str, out: Path) -> str:
    return "\n".join([
        "* neuralcompact SPICE benchmark", ".control", *model_lines[:1], ".endc", *model_lines[1:],
        *body, ".control", analysis, "set wr_singlescale", "option numdgt=12",
        f"wrdata {out.as_posix()} {vecs}", "rusage all", ".endc", ".end", ""])


def run_once(ngspice: str, text: str, out: Path, timeout: float) -> dict[str, Any]:
    cir = out.with_suffix(".cir")
    cir.write_text(text)
    out.unlink(missing_ok=True)
    t0 = time.perf_counter()
    try:
        sim = subprocess.run([ngspice, "-b", str(cir)], capture_output=True, text=True,
                             timeout=timeout, check=False)
    except subprocess.TimeoutExpired:
        return {"converged": False, "reason": "timeout", "wall_s": time.perf_counter() - t0}
    wall = time.perf_counter() - t0
    log = sim.stdout + sim.stderr
    ana = re.search(r"Total analysis time \(seconds\) = ([\d.eE+-]+)", log)
    iters = re.search(r"Total iterations = (\d+)", log)
    data = np.loadtxt(out, ndmin=2) if out.exists() and out.stat().st_size else None
    bad = sim.returncode != 0 or bool(_FAIL.search(log)) or data is None or not np.isfinite(data).all()
    return {"converged": not bad, "wall_s": wall,
            "analysis_s": float(ana.group(1)) if ana else None,
            "iterations": int(iters.group(1)) if iters else None,
            "data": data, "log_tail": log[-800:] if bad else None}


def ring_frequency(t: np.ndarray, v: np.ndarray, vdd: float = VDD) -> float | None:
    """Oscillation frequency from rising VDD/2 crossings in the second half of the run."""
    keep = t >= t[-1] / 2
    t, v = t[keep], v[keep]
    up = np.where((v[:-1] < vdd / 2) & (v[1:] >= vdd / 2))[0]
    if len(up) < 3:
        return None  # did not oscillate
    tc = t[up] + (vdd / 2 - v[up]) * (t[up + 1] - t[up]) / (v[up + 1] - v[up])
    return float(1.0 / np.mean(np.diff(tc)))


def _stats(xs: list[float]) -> dict[str, float] | None:
    xs = [x for x in xs if x is not None]
    if not xs:
        return None
    q1, med, q3 = np.percentile(xs, [25, 50, 75])
    return {"median": float(med), "iqr": float(q3 - q1), "n": len(xs)}


def _summary(name: str, runs: list[dict]) -> dict[str, Any]:
    cold, warm = runs[0], runs[1:]
    data = next((r["data"] for r in runs if r["converged"]), None)
    s: dict[str, Any] = {
        "converged": f"{sum(r['converged'] for r in runs)}/{len(runs)}",
        "analysis_s": _stats([r["analysis_s"] for r in warm if r["converged"]]),
        "wall_s": _stats([r["wall_s"] for r in warm if r["converged"]]),
        "iterations": next((r["iterations"] for r in runs if r["converged"]), None),
        "cold": {k: cold.get(k) for k in ("converged", "analysis_s", "wall_s")},
        "failure_log": next((r["log_tail"] for r in runs if not r["converged"]), None),
    }
    # One behavioural number per circuit, so a fast-but-wrong model shows up next to its time.
    if data is not None:
        if name == "dc_id_vd":
            s["ion_A"] = float(abs(data[-1, 1]))            # Vg = Vd = VDD, last point
        elif name == "inverter_dc":
            vin, vout = data[:, 0], data[:, 1]
            s["switch_point_V"] = float(np.interp(VDD / 2, vout[::-1], vin[::-1]))
        elif name.startswith("ring_osc"):
            s["frequency_Hz"] = ring_frequency(data[:, 0], data[:, 1])
    return s


def stress_scenarios(n: int, seed: int = 0) -> list[dict[str, Any]]:
    """Randomised transient runs (plan: stress set): supply, time step, start state, tolerance.
    Seeded, so both models and every rerun get the same list."""
    rng = np.random.default_rng(seed)
    out = []
    for i in range(n):
        vdd = round(float(rng.uniform(0.5, 0.9)), 3)
        out.append({"id": i, "circuit": str(rng.choice(["inverter_tran", "ring_osc_11"])),
                    "vdd": vdd, "tstep": str(rng.choice(["0.5p", "1p", "2p", "5p"])),
                    "reltol": float(rng.choice([1e-3, 1e-4])),
                    "ic": [round(float(x), 3) for x in rng.uniform(0, vdd, 2)]})
    return out


def stress_netlist_parts(sc: dict[str, Any], dev) -> tuple[list[str], str, str]:
    body, _, vecs = circuits(dev, sc["vdd"])[sc["circuit"]]
    a, b = sc["ic"]
    ic = f".ic v(s1)={a} v(s2)={b}" if sc["circuit"].startswith("ring") else f".ic v(out)={a}"
    body = [x for x in body if not x.startswith(".ic")] + [ic, f".option reltol={sc['reltol']:g}"]
    return body, f"tran {sc['tstep']} 10n", vecs


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def main(argv: list[str] | None = None) -> dict[str, Any]:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--run", required=True, type=Path, help="runs/<run_id> with model.va")
    ap.add_argument("--va", type=Path, default=None, help="Verilog-A file (default <run>/model.va)")
    ap.add_argument("--bsimcmg-osdi", type=Path, default=os.environ.get("BSIMCMG_OSDI"))
    ap.add_argument("--card", type=Path, default=os.environ.get("BSIMCMG_MODELCARD"),
                    help="ASAP7 HSPICE .pm card")
    ap.add_argument("--flavor", default="nmos_rvt")
    ap.add_argument("--L", default="21n")
    ap.add_argument("--nfin", type=int, default=3)
    ap.add_argument("--repeats", type=int, default=10)
    ap.add_argument("--scenarios", type=int, default=50, help="stress-set size (0 = skip)")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--timeout", type=float, default=300.0)
    ap.add_argument("--out", type=Path, default=None, help="default runs/spice-bench-<time>")
    a = ap.parse_args(argv)
    if not a.bsimcmg_osdi or not a.card:
        ap.error("need --bsimcmg-osdi and --card (or BSIMCMG_OSDI / BSIMCMG_MODELCARD)")
    openvaf, ngspice = _tool("OPENVAF_BIN", "openvaf"), _tool("NGSPICE_BIN", "ngspice")
    if not openvaf or not ngspice:
        raise SystemExit("ngspice and OpenVAF must be on PATH (or NGSPICE_BIN / OPENVAF_BIN)")

    va = a.va or a.run / "model.va"
    va_text = va.read_text()
    t0 = time.perf_counter()
    nn_osdi, log = compile_osdi(va_text, openvaf)
    if nn_osdi is None:
        raise SystemExit(f"OpenVAF failed:\n{log[-2000:]}")
    compile_s = time.perf_counter() - t0
    module = re.search(r"^\s*module\s+(\w+)", va_text, re.MULTILINE).group(1)
    # igcmod=0: gate tunnelling off, so Ids is the channel current, as in the training data.
    card = asap7_to_ngspice(a.card.read_text(), a.flavor, {"igcmod": 0})

    models = {
        "neural": ([f"pre_osdi {nn_osdi.as_posix()}", f".model nfet {module}"],
                   lambda k, d, g, s: f"N{k} {d} {g} {s} nfet"),
        "bsimcmg": ([f"pre_osdi {a.bsimcmg_osdi.as_posix()}", card],
                    lambda k, d, g, s: f"N{k} {d} {g} {s} {s} nfet L={a.L} NFIN={a.nfin}"),
    }
    results: dict[str, dict[str, Any]] = {}
    with tempfile.TemporaryDirectory() as tmp:
        for mname, (mlines, dev) in models.items():
            for cname, (body, analysis, vecs) in circuits(dev).items():
                out = Path(tmp) / f"{mname}_{cname}.txt"
                text = netlist(mlines, body, analysis, vecs, out)
                runs = [run_once(ngspice, text, out, a.timeout) for _ in range(1 + a.repeats)]
                results.setdefault(cname, {})[mname] = _summary(cname, runs)
                print(f"{cname:15s} {mname:8s} {results[cname][mname]['converged']:>6s} "
                      f"{results[cname][mname]['analysis_s']}", flush=True)

        scenarios = stress_scenarios(a.scenarios, a.seed)
        stress: dict[str, Any] = {"seed": a.seed, "scenarios": scenarios}
        for mname, (mlines, dev) in models.items():
            outcome = []
            for sc in scenarios:
                out = Path(tmp) / f"{mname}_stress{sc['id']}.txt"
                r = run_once(ngspice, netlist(mlines, *stress_netlist_parts(sc, dev), out), out,
                             a.timeout)
                outcome.append({"id": sc["id"], "converged": r["converged"],
                                "analysis_s": r.get("analysis_s"), "log_tail": r.get("log_tail")})
            ok = sum(o["converged"] for o in outcome)
            stress[mname] = {"converged": f"{ok}/{len(outcome)}",
                             "convergence_rate": ok / len(outcome) if outcome else None,
                             "runs": outcome}
            print(f"stress          {mname:8s} {ok}/{len(outcome)}", flush=True)

    for r in results.values():  # ratio of measured medians, > 1 means the neural model is faster
        nn, bs = (r[m]["analysis_s"] for m in ("neural", "bsimcmg"))
        r["bsimcmg_over_neural_analysis_time"] = bs["median"] / nn["median"] if nn and bs and nn["median"] else None

    git = subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True,
                         check=False).stdout.strip()
    ver = subprocess.run([ngspice, "-v"], capture_output=True, text=True, check=False).stdout
    report = {
        "check": "spice_benchmark", "created_at": datetime.now(UTC).isoformat(),
        "neural_run_id": a.run.name, "git_sha": git,
        "ngspice": next((ln.strip("* ") for ln in ver.splitlines() if "ngspice-" in ln), None),
        "openvaf": subprocess.run([openvaf, "--version"], capture_output=True, text=True,
                                  check=False).stdout.strip(),
        "machine": {"platform": platform.platform(), "cpu": platform.processor(),
                    "cpu_count": os.cpu_count()},
        "neural_va_sha256": _sha(va), "neural_compile_s": compile_s,
        "bsimcmg_osdi_sha256": _sha(a.bsimcmg_osdi), "card_sha256": _sha(a.card),
        "bsimcmg_device": {"flavor": a.flavor, "L": a.L, "NFIN": a.nfin, "igcmod": 0},
        "vdd": VDD, "load": {"R": RLOAD, "C": CLOAD}, "repeats": a.repeats,
        "spice_options": "ngspice defaults (no .option line), identical for both models",
        "circuits": results,
        "stress": stress,
    }
    out_dir = a.out or Path("runs") / f"spice-bench-{datetime.now():%Y%m%d-%H%M%S}"
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "spice_report.json").write_text(json.dumps(report, indent=2))
    print(f"wrote {out_dir / 'spice_report.json'}")
    return report


if __name__ == "__main__":
    main()
