"""Run the registered Python cells in order in a fresh process and working directory."""

import base64
import contextlib
import csv
import io
import json
import sys
import time
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np


def rf_inputs():
    folder = Path("datasets/gan_rf")
    streams = {}
    with (folder / "gan_rf_pa_data.csv").open() as f:
        for row in csv.DictReader(f):
            stream = streams.setdefault((row["pa_device"], row["split"]), {})
            idx = int(row["sample_idx"])
            if idx in stream:
                raise ValueError("Duplicate RF sample_idx within a split.")
            stream[idx] = [float(row[k]) for k in ("I_in", "Q_in", "I_out", "Q_out")]
    for name, fs in (("APA_200MHz", 983.04), ("APA_200MHz_b", 983.04), ("DPA_200MHz", 800.0)):
        arrays = {}
        for split in ("train", "test"):
            stream = streams[name, split]
            if len(stream) < 2049:
                raise ValueError("RF spectral analysis needs at least 2049 samples per split.")
            a = np.array([stream[i] for i in sorted(stream)], dtype=np.float32)
            arrays["x_" + split[:2]] = a[:, :2]
            arrays["y_" + split[:2]] = a[:, 2:]
        np.savez(folder / (name + ".npz"), fs_mhz=fs, bw_mhz=200.0, **arrays)


def scores(key, ns):
    if key == "gan_rf":
        return {
            name + " NMSE (dB)": float(res["test_nmse_db"])
            for name, res in ns["bench_results"].items()
        }
    if key == "mtj":
        return {
            "mz_r2": ns["mz_r2"],
            "resistance_r2": ns["r_r2"],
            "test_nll": ns["base_flow_res"]["test_nll"],
            "pit_ks": ns["base_flow_res"]["pit_ks"],
        }
    return {k: float(v) for k, v in ns["base_result"]["test_metrics"].items() if np.isscalar(v)}


def transfers(key, ns):
    if key == "gan_rf":
        return {
            name: {"test_nmse_db": float(r["test_nmse_db"])} for name, r in ns["tl_res"].items()
        }
    if key == "mtj":
        return {
            str(k): {m: float(r[m]) for m in ("test_nll", "pit_ks")}
            for k, r in ns["tl_flow_res"].items()
        }
    results = ns["tl_res" if key == "mosfet_45nm" else "tl_results"]
    return {
        str(k): {m: float(v) for m, v in r["test_metrics"].items() if np.isscalar(v)}
        for k, r in results.items()
    }


def run(key, filename):
    start = time.monotonic()
    if key == "gan_rf":
        rf_inputs()
    book = json.loads(Path(filename).read_text())
    ns = {"__name__": "__main__"}
    images = []

    def show():
        for number in plt.get_fignums():
            path = Path(f"plot-{len(images) + 1}.png")
            plt.figure(number).savefig(path, dpi=110, bbox_inches="tight")
            images.append(path)
            plt.close(number)

    plt.show = show
    for i, cell in enumerate(book["cells"]):
        if cell["cell_type"] != "code":
            continue
        print("Cell", i, flush=True)
        before = len(images)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            exec(compile("".join(cell["source"]), f"{filename} cell {i}", "exec"), ns)  # noqa: S102 - registered repository cells only
        cell["execution_count"] = i
        cell["outputs"] = [{"output_type": "stream", "name": "stdout", "text": out.getvalue()}]
        for path in images[before:]:
            cell["outputs"].append(
                {
                    "output_type": "display_data",
                    "metadata": {},
                    "data": {"image/png": base64.b64encode(path.read_bytes()).decode()},
                }
            )
    Path("executed.ipynb").write_text(json.dumps(book))
    result = {
        "metrics": scores(key, ns),
        "transfers": transfers(key, ns),
        "seconds": round(time.monotonic() - start, 2),
    }
    Path("scores.json").write_text(json.dumps(result, allow_nan=False))


if __name__ == "__main__":
    run(*sys.argv[1:])
