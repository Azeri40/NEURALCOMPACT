"""Verify the lab's notebook checkpoints and OpenVAF variants, per run and module."""

import ast
import csv
import hashlib
import json
import re
import subprocess
import sys
import threading
import zipfile

import numpy as np
import torch
from scipy.integrate import solve_ivp
from torch import nn

from backend.lab.catalog import ROOT, RUNS, notebook
from neuralcompact.export.notebook import portable

CHECKS = ROOT / "runs/spice-checks"
LIMIT = 1e-6
LOAD_LOCK = threading.Lock()
OPTIONS = ".option reltol=1e-10 abstol=1e-20 vntol=1e-13 itl1=200 itl4=100"
CLASSES = {
    "gaa": "PiMLP_GAA",
    "tft": "PiMLP_TFT",
    "mosfet_45nm": "PiMLP_CMOS",
    "mtj": "EquivariantSphericalNeuralODE",
    "reram": "PiRNN",
    "feram": "PiGRU",
    "gan_rf": "PhaseEquivariantTCN",
}


def load_model(key, folder, name):
    # Import only the repository's class definitions, never uploaded or executed notebooks.
    code = []
    for cell in json.loads(notebook(key).read_text())["cells"]:
        if cell["cell_type"] == "code":
            code.extend(
                n
                for n in ast.parse("".join(cell["source"])).body
                if isinstance(n, ast.ClassDef) and n.name in (CLASSES[key], "CausalConv1d")
            )
    ns = {
        "torch": torch,
        "nn": nn,
        "F": nn.functional,
        "np": np,
        "HIDDEN_SIZE": 20 if key == "reram" else 16,
        "HIDDEN_DIMS": (48, 32, 16) if key == "tft" else (32, 32, 16),
        "P_STD": 1.0,
        "A_EFF_CM2": 1e-4,
        "I0_A": 1e-6 if key == "tft" else 1e-5,
        "C0_F": 1e-16,
    }
    exec(compile(ast.Module(code, type_ignores=[]), str(notebook(key)), "exec"), ns)  # noqa: S102
    net = ns[CLASSES[key]]()
    weights = folder / "runs" / (("pirnn" if key == "reram" else key) + "_weights")
    if key == "gaa":
        file = "pimlp_gaa_base.pt" if "base" in name else name.replace("1p5", "1.5") + ".pt"
    elif key == "tft":
        file = (
            "pimlp_base_A1_L20um.pt"
            if "L20" in name
            else "pimlp_tl_A1L20_to_" + name.split("_")[2] + "L5um.pt"
        )
    elif key == "mosfet_45nm":
        file = (
            "pimlp_cmos_base_45nm.pt"
            if "base" in name
            else f"pimlp_cmos_tl_45nm_to_{name.split('_')[2]}_tt_25C.pt"
        )
    elif key == "mtj":
        file = "mtj_neural_ode_D40nm.pt"
    elif key == "reram":
        width = name.split("_")[-1][1:]
        file = "pirnn_base_W5nm.pt" if width == "5nm" else f"pirnn_tl_W5to{width}.pt"
    elif key == "feram":
        file = "pigru_base_f100Hz.pt" if "f100Hz" in name else "pigru_tl_f100to1000Hz.pt"
    else:
        file = "tcn_base_APA_200MHz.pt" if "APA" in name else "tcn_tl_APA_200MHz_to_DPA_200MHz.pt"
    with (
        LOAD_LOCK,
        torch.serialization.safe_globals(
            [np._core.multiarray._reconstruct, np.ndarray, np.dtype, np.dtypes.Float64DType]
        ),
    ):
        ck = torch.load(weights / file, map_location="cpu", weights_only=True)
    net.load_state_dict(ck.get("state_dict", ck))
    # The exporter freezes softplus(raw_vlin) in the trained float32 dtype.
    if hasattr(net, "v_lin"):
        frozen = net.v_lin().item()
        net.v_lin = lambda: frozen
    return net.double().eval(), ck


def measure(ref, got):
    ref, got = np.asarray(ref), np.asarray(got)
    if ref.shape != got.shape or not ref.size or not np.all(np.isfinite([ref, got])):
        raise ValueError("Missing or nonfinite comparison points")
    peak = float(np.max(np.abs(ref)))
    if peak == 0:
        raise ValueError("Degenerate reference sweep")
    return float(np.max(np.abs(ref - got)) / peak)


def simulate(dest, circuit, commands, filename):
    deck = f"""* NeuralCompact {dest.name}
{OPTIONS}
.control
pre_osdi ./dut.osdi
.endc
.model dut {dest.name}
{circuit}
.control
set wr_singlescale
option numdgt=16
{commands}
quit
.endc
.end
"""
    (dest / (filename + ".cir")).write_text(deck)
    out = dest / (filename + ".txt")
    out.unlink(missing_ok=True)
    with (dest / (filename + ".log")).open("w") as log:
        r = subprocess.run(
            ["ngspice", "-n", "-b", filename + ".cir"],
            cwd=dest,
            stdout=log,
            stderr=subprocess.STDOUT,
            timeout=240,
            check=False,
        )
    messages = (dest / (filename + ".log")).read_text()
    if (
        r.returncode
        or not out.exists()
        or re.search(
            "error|failed|aborted|singular matrix|timestep too small|no convergence|not found|fatal",
            messages,
            re.IGNORECASE,
        )
    ):
        raise RuntimeError(f"Invalid simulation, see {filename}.log")
    return np.loadtxt(out, ndmin=2)


def static(key, net, ck, d):
    vmax = ck.get("vdd", 20 if key == "tft" else 0.5)
    start = -10 if key == "tft" else 0
    cir = "n1 d g 0 dut\nvg g 0 dc 0 ac 1\nvd d 0 0"
    cmd = f"dc vg {start} {vmax} {(vmax - start) / 20} vd 0 {vmax} {vmax / 10}\nwrdata dc.txt v(g) v(d) i(vd)"
    a = simulate(d, cir, cmd, "dc")
    if len(a) != 231:
        raise ValueError("Incomplete DC sweep")

    def forward(vg, vd):
        g = torch.tensor(vg, dtype=torch.double).reshape(-1, 1)
        v = torch.tensor(vd, dtype=torch.double).reshape(-1, 1)
        if key == "gaa":
            geom = ck.get("target_geom", ck["base_geom"])
            return net(g, v, torch.tensor([geom], dtype=torch.double).expand(len(g), 3)), None
        if key == "tft":
            length = ck.get("target_device", ck["base_device"])[1]
            return net(g, v, torch.full_like(g, 10 / length)), None
        return net(g, v, vmax)

    ids, _ = forward(a[:, 1], a[:, 2])
    errors = {"Ids_A": measure(ids.numpy().ravel(), -a[:, 3])}
    if key != "tft":
        biases = [(x * vmax, y * vmax) for x in (0, 0.25, 0.5, 0.75, 1) for y in (0, 0.5, 1)]
        cmds = ["set appendwrite"]
        for x, y in biases:
            cmds.extend(
                [
                    f"alter vg dc = {x}",
                    f"alter vd dc = {y}",
                    "ac lin 1 1e6 1e6",
                    "wrdata ac.txt imag(i(vg))",
                ]
            )
        a = simulate(d, cir, "\n".join(cmds), "ac")
        if key == "gaa":
            l, r, t = ck.get("target_geom", ck["base_geom"])
            cap = np.full(len(biases), 2 * np.pi * 3.453e-11 * l * 1e-9 / np.log1p(t / r))
        else:
            cap = forward(*zip(*biases))[1].numpy().ravel()
        errors["Cgg_F"] = measure(cap, -a[:, 1] / (2 * np.pi * 1e6))
    # A finite load exercises Newton feedback, unlike ideal two-source sweeps.
    transient = simulate(
        d,
        f"""n1 d g 0 dut
vs supply 0 {vmax}
rd supply d 10k
cl d 0 1p
vg g 0 pulse({start} {vmax} 1n 2n 2n 30n 60n)""",
        "tran 0.2n 120n 0 0.2n\nwrdata loaded.txt v(g) v(d)",
        "loaded",
    )
    if (
        transient[-1, 0] < 119.99e-9
        or not np.isfinite(transient).all()
        or np.ptp(transient[:, 2]) < 1e-9
    ):
        raise ValueError("Incomplete or constant loaded transient")
    return errors, 231


def mtj(net, d):
    errors = {}
    for ratio in (2.1, 3.0):
        current = 48.65e-6 * ratio
        name = "tran" + str(int(ratio * 10))
        a = simulate(
            d,
            f"n1 p 0 dut\nid 0 p {current:.16e}",
            f"tran 0.2p 6n 0 0.2p\nwrdata {name}.txt v(p)",
            name,
        )
        if a[-1, 0] < 5.99999e-9 or a[0, 0] != 0:
            raise ValueError("Incomplete transient")

        def rhs(_, xyz, ratio=ratio):
            m = torch.tensor(xyz).reshape(1, 3)
            return net.rhs(m, torch.tensor([[ratio]], dtype=torch.double)).numpy()[0]

        t = a[:, 0] * 1e9
        sol = solve_ivp(
            rhs,
            (0, t[-1]),
            [np.sin(0.0804), 0, -np.cos(0.0804)],
            method="DOP853",
            rtol=1e-11,
            atol=1e-13,
            t_eval=t,
        )
        if not sol.success:
            raise ValueError(sol.message)
        errors[f"R_ohm_{ratio}Ic"] = measure(2000 / (0.7 + 0.3 * sol.y[2]), a[:, 1] / current)
    return errors, len(t)


def sampled_deck(source, inputs, feram=False):
    rf = len(inputs) == 2
    cir = "n1 p q io qo dut\nvin p 0 0\nvq q 0 0" if rf else "n1 p 0 dut\nvin p 0 0"
    cmd = ["set appendwrite", "let idx=0"]
    for j, x in enumerate(inputs):
        cmd.append(f"let wave{j}=vector({len(x)})")
        cmd.extend(f"let wave{j}[{i}] = {v:.16e}" for i, v in enumerate(x))
    cmd.extend([f"repeat {len(inputs[0])}", "alter vin = wave0[idx]"])
    if rf:
        cmd.append("alter vq = wave1[idx]")
    cmd.extend(
        [
            "op",
            "wrdata samples.txt "
            + ("v(io) v(qo)" if rf else "i(vin)" + (" @n1[pol]" if feram else "")),
        ]
    )
    for slot, first, count in re.findall(r"real next(\d+); // shift (\d+) (\d+)", source):
        start = int(first)
        for k in reversed(range(start + 1, start + int(count))):
            cmd.append(f"altermod dut hist{k} = @dut[hist{k - 1}]")
        cmd.append(f"altermod dut hist{start} = @n1[next{slot}]")
    if feram:
        cmd.append("altermod dut started = 1")
    cmd.extend(["destroy $curplot", "let idx=idx+1", "end"])
    return cir, "\n".join(cmd)


def sampled(key, net, ck, d, folder, source):
    inputs = folder / "datasets" / key
    if key == "gan_rf":
        path = "APA_200MHz.npz" if "APA" in d.name else "DPA_200MHz.npz"
        x = np.load(inputs / path)["x_te"][:128].astype(float)
        pred = net(torch.tensor(x)[None, :, :]).numpy()[0]
        y = (pred[:, 0] + 1j * pred[:, 1]) * ck["G0"]
        a = simulate(d, *sampled_deck(source, x.T), "samples")
        return {"I": measure(y.real, a[:, 1]), "Q": measure(y.imag, a[:, 2])}, len(a)
    pattern = "*freq*.csv" if key == "feram" and folder == ROOT else "*.csv"
    with next(inputs.glob(pattern)).open() as f:
        rows = list(csv.DictReader(f))
    if key == "reram":
        w = float(d.name.split("_")[-1][1:-2])
        v = np.array([float(r["V"]) for r in rows if abs(float(r["W"]) * 1e9 - w) < 1e-4])
        x = torch.tensor(v[:, None])
        prev = torch.cat([torch.zeros_like(x[:1]), x[:-1]])
        scaled = net(x, torch.full_like(x, w / 10), prev).numpy().ravel()
        base = np.array([float(r["I"]) for r in rows if abs(float(r["W"]) * 1e9 - 5) < 1e-4])
        logs = np.log(np.abs(base[::2]) + 1e-18)
        y = np.tanh(v / 1e-3) * np.exp(scaled * np.ptp(logs) + logs.min())
        a = simulate(d, *sampled_deck(source, [v]), "samples")
        return {"signed_I_A": measure(y, -a[:, 1])}, len(a)
    freq = ck.get("target_freq_hz", ck["base_freq_hz"])
    points = [r for r in rows if float(r["freq_Hz"]) == freq]
    v = np.array([float(r["V"]) for r in points])
    dt = np.diff([float(r["time_s"]) for r in points]).mean()
    vn = v / ck["v_scale"]
    vp = np.r_[vn[0], vn[:-1]]
    x = torch.tensor(np.column_stack([vn, vp, vn - vp, np.full_like(vn, np.log10(freq / 100))]))
    pol, current = net(x, dt, ck["p_std"], ck["a_eff_cm2"])
    a = simulate(d, *sampled_deck(source, [v], True), "samples")
    intervals = -a[1:, 1]
    centered = np.r_[intervals[0], (intervals[:-1] + intervals[1:]) / 2, intervals[-1]]
    return {
        "P_uC_cm2": measure(pol.numpy().ravel() * ck["p_std"] + ck["p_mean"], a[:, 2]),
        "centered_I_A": measure(current.numpy().ravel(), centered),
    }, len(a)


def package(d, report):
    decks = {
        "gaa": ["dc", "ac", "loaded"],
        "mosfet_45nm": ["dc", "ac", "loaded"],
        "tft": ["dc", "loaded"],
        "mtj": ["tran21", "tran30"],
    }.get(report["device"], ["samples"])
    text = """Run from this directory with sh run.sh after installing OpenVAF and ngspice.
The script compiles the supplied source, then runs the supplied decks. Use a fresh
output directory for every manual simulation, since some decks append results.
report.json contains the checkpoint comparison at generation time.
Run python -m neuralcompact.spice.notebooks from the project for fresh comparisons.
"""
    if decks == ["samples"]:
        text += """
This is a sampled model. Each OP reads the previous sample from model parameters.
Use the companion control loop to shift the state once per input row. A bare
transient analysis will not advance state. The deck contains the input waveform.
FeRAM returns backward interval current after the first sample. The verifier
averages adjacent intervals for the notebook's centered derivative, using
one-sided endpoints. ReRAM uses the export's tanh polarity convention.
GaN uses the first 128 complex test samples, including warm-up.
"""
    script = f"""#!/bin/sh
set -eu
out=$(mktemp -d ./simulation.XXXXXXXX)
cp {d.name}.va *.cir "$out/"
cd "$out"
openvaf -O 1 {d.name}.va -o dut.osdi
"""
    temp = d / "bundle.tmp"
    with zipfile.ZipFile(temp, "w", zipfile.ZIP_DEFLATED) as z:
        z.write(d / (d.name + ".va"), d.name + ".va")
        for name in decks:
            z.write(d / (name + ".cir"), name + ".cir")
            script += f"ngspice -n -b {name}.cir > {name}.log 2>&1\ntest -s {name}.txt\n"
        z.writestr("run.sh", script + 'echo "Results in $out"\n')
        z.writestr("README.txt", text)
        z.writestr("report.json", json.dumps(report, indent=2))
    temp.replace(d / "bundle.zip")


@torch.no_grad()
def verify(p):
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", p.stem):
        raise ValueError("Invalid Verilog-A module name")
    folder = p.parents[2]
    if folder == ROOT:
        key = p.parent.name.removesuffix("_verilog_a").replace("pirnn", "reram")
        run_id = "originals"
    else:
        key = json.loads((folder / "record.json").read_text())["device"]
        run_id = folder.name
    d = CHECKS / run_id / p.stem
    d.mkdir(parents=True, exist_ok=True)
    raw = p.read_text()
    source = portable(raw)
    (d / p.name).write_text(source)
    bench = {
        "gaa": "DC + AC + loaded transient",
        "tft": "DC + loaded transient",
        "mosfet_45nm": "DC + AC + loaded transient",
        "mtj": "Transient resistance at 2.1 and 3.0 Ic",
    }.get(key, "Sampled operating points")
    report = {
        "bench": bench,
        "source_sha256": hashlib.sha256(raw.encode()).hexdigest(),
        "run": run_id,
        "device": key,
        "module": p.stem,
        "limit": LIMIT,
        "sha256": hashlib.sha256(source.encode()).hexdigest(),
    }
    try:
        with (d / "compile.log").open("w") as log:
            subprocess.run(
                ["openvaf", "-O", "1", p.name, "-o", "dut.osdi"],
                cwd=d,
                stdout=log,
                stderr=subprocess.STDOUT,
                timeout=240,
                check=True,
            )
        report["compiled"] = True
        net, ck = load_model(key, folder, p.stem)
        if key == "mtj":
            errors, count = mtj(net, d)
        elif key in ("gaa", "tft", "mosfet_45nm"):
            errors, count = static(key, net, ck, d)
        else:
            errors, count = sampled(key, net, ck, d, folder, source)
        report.update(
            converged=True, points=count, errors=errors, passed=max(errors.values()) <= LIMIT
        )
    except (ValueError, RuntimeError, KeyError, OSError, subprocess.SubprocessError) as exc:
        report.update(passed=False, error=str(exc))
    report["definition"] = (
        "Maximum absolute error divided by peak absolute Python output, per signal"
    )
    report["reference"] = (
        "Float64 evaluation of notebook network with trained weights and frozen export constants"
    )
    if report["passed"]:
        package(d, report)
    temp = d / "report.tmp"
    temp.write_text(json.dumps(report, indent=2))
    temp.replace(d / "report.json")
    print(folder.name[:4], p.stem, report.get("errors", report.get("error")), flush=True)
    return report


if __name__ == "__main__":
    from concurrent.futures import ThreadPoolExecutor

    torch.set_num_threads(1)
    if sys.argv[1:2] == ["--single"]:
        from pathlib import Path

        rid, name, destination = sys.argv[2:]
        CHECKS = Path(destination)
        (source_path,) = (RUNS / rid).glob(f"runs/*_verilog_a/{name}")
        sys.exit(0 if verify(source_path)["passed"] else 1)
    files = sorted(RUNS.glob("*/runs/*verilog_a/*.va"))
    if sys.argv[1:] == ["--originals"]:
        files = sorted(ROOT.glob("runs/*verilog_a/*.va"))
    elif sys.argv[1:]:
        files = [p for p in files if any(s in str(p) for s in sys.argv[1:])]
    with ThreadPoolExecutor(3) as pool:
        results = list(pool.map(verify, files))
    sys.exit(0 if results and all(r["passed"] for r in results) else 1)
