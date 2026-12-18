"""Run one registered notebook export locally. Never accept circuits or code from HTTP."""

import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import JSONResponse

from .catalog import ROOT, RUNS
from .jobs import spice_lock

router = APIRouter(prefix="/api/lab/simulate")
executor = ThreadPoolExecutor(max_workers=1)
guard = threading.Lock()
jobs = {}


def source(rid, name):
    if not re.fullmatch("[a-f0-9]{32}", rid) or not re.fullmatch(r"[a-zA-Z_]\w*\.va", name):
        raise HTTPException(404)
    folder = RUNS / rid
    record = folder / "record.json"
    if not record.is_file():
        raise HTTPException(404)
    run = json.loads(record.read_text())
    if run["status"] != "complete" or name not in run.get("files", []):
        raise HTTPException(404)
    files = list(folder.glob(f"runs/*_verilog_a/{name}"))
    if len(files) != 1:
        raise HTTPException(404)
    return files[0]


def simulate(path):
    rid = path.parents[2].name
    key = (rid, path.name)
    dest = RUNS.parent / "spice-checks" / rid / path.stem
    try:
        dest.mkdir(parents=True, exist_ok=True)
        with spice_lock, tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
            jobs[key] = {"state": "running"}
            with (dest / "simulation.log").open("w") as log:
                subprocess.run(
                    [
                        sys.executable,
                        "-m",
                        "neuralcompact.spice.notebooks",
                        "--single",
                        rid,
                        path.name,
                        tmp,
                    ],
                    cwd=ROOT,
                    stdout=log,
                    stderr=subprocess.STDOUT,
                    timeout=900,
                    env=dict(os.environ, OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1"),
                    check=False,
                )
            # Keep the previous successful traces available if the new check fails.
            result = Path(tmp) / rid / path.stem
            report = json.loads((result / "report.json").read_text())
            if not report["passed"]:
                jobs[key] = {
                    "state": "failed",
                    "message": report.get("error", "Parity exceeded the limit."),
                }
                return
            for item in sorted(result.iterdir(), key=lambda p: p.name == "report.json"):
                item.replace(dest / item.name)
            jobs[key] = {"state": "complete"}
    except (OSError, subprocess.SubprocessError, ValueError, KeyError):
        jobs[key] = {
            "state": "failed",
            "message": "Verification stopped. Check simulation.log for this variant.",
        }


def available():
    return all(shutil.which(tool) for tool in ("openvaf", "ngspice"))


@router.post("/{rid}/{name}", status_code=202)
def start(rid: str, name: str):
    path = source(rid, name)
    if not available():
        return JSONResponse({"message": "OpenVAF or ngspice is missing from the server PATH."}, 409)
    with guard:
        if any(j["state"] in ("queued", "running") for j in jobs.values()):
            return JSONResponse(
                {"message": "A simulation is already in progress. Try again shortly."}, 409
            )
        jobs[rid, name] = {"state": "queued"}
        executor.submit(simulate, path)
    return {"state": "queued"}


def traces(folder, key):
    def rows(name):
        with (folder / (name + ".txt")).open() as f:
            return [list(map(float, line.split())) for line in f if line.strip()]

    charts = []

    def chart(title, x, y, series):
        charts.append(
            {
                "title": title,
                "xLabel": x,
                "yLabel": y,
                "series": [{"name": label, "points": points} for label, points in series.items()],
            }
        )

    if key in ("gaa", "mosfet_45nm", "tft"):
        dc = {}
        for _, gate, drain, i in rows("dc"):
            dc.setdefault(f"{drain:.3g} V", []).append([gate, -i])
        chart("Drain current by drain bias", "Gate (V)", "Ids (A)", dc)
        pulse = rows("loaded")
        chart(
            "Loaded pulse",
            "Time (ns)",
            "Voltage (V)",
            {
                label: [[v[0] * 1e9, v[col]] for v in pulse]
                for col, label in [(1, "Gate"), (2, "Drain")]
            },
        )
        if key != "tft":
            ac = rows("ac")
            chart(
                "Gate capacitance at 1 MHz",
                "Vgs / Vmax",
                "Cgg (fF)",
                {
                    f"Vds = {j / 2:g} × Vmax": [
                        [i / 4, -a[1] * 1e15 / (2 * math.pi * a[0])] for i, a in enumerate(ac[j::3])
                    ]
                    for j in range(3)
                },
            )
    elif key == "mtj":
        for ratio in (21, 30):
            data = rows(f"tran{ratio}")
            stride = max(1, len(data) // 800)
            chart(
                f"Switching at {ratio / 10:g} × Ic",
                "Time (ns)",
                "Resistance (Ω)",
                {
                    "MTJ": [
                        [t * 1e9, v / (48.65e-6 * ratio / 10)]
                        for t, v in data[:-1:stride] + data[-1:]
                    ]
                },
            )
    else:
        data = rows("samples")
        if key == "gan_rf":
            chart(
                "Baseband output",
                "Sample",
                "Amplitude",
                {
                    label: [[i, v[col]] for i, v in enumerate(data)]
                    for col, label in [(1, "I"), (2, "Q")]
                },
            )
        else:
            chart(
                "Interval current" if key == "feram" else "Signed current",
                "Sample",
                "Current (A)",
                {"Current": [[i, -v[1]] for i, v in enumerate(data)]},
            )
            if key == "feram":
                chart(
                    "Polarization",
                    "Sample",
                    "P (µC/cm²)",
                    {"P": [[i, v[2]] for i, v in enumerate(data)]},
                )
    return charts


@router.get("/{rid}/{name}")
def status(rid: str, name: str):
    path = source(rid, name)
    folder = RUNS.parent / "spice-checks" / rid / path.stem
    job = jobs.get((rid, name), {"state": "idle"})
    result = {**job, "available": available()}
    report = folder / "report.json"
    if job["state"] in ("running", "queued") or not report.is_file():
        return result
    info = json.loads(report.read_text())
    result.update(
        report=info, updated=datetime.fromtimestamp(report.stat().st_mtime, UTC).isoformat()
    )
    if info["passed"]:
        try:
            result["charts"] = traces(folder, info["device"])
        except (OSError, ValueError, IndexError):
            result["message"] = "Trace files unavailable. Run the simulation again."
    return result
