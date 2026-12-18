import json
import os
import shutil
import subprocess
import sys
import threading
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from .catalog import BOOKS, ROOT, RUNS, prepare

spice_lock = threading.Lock()


def save(folder, record):
    tmp = folder / "pending.json"
    tmp.write_text(json.dumps(record))
    tmp.replace(folder / "record.json")


def create(key, uploads):
    folder = RUNS / uuid4().hex
    folder.mkdir(parents=True)
    record = prepare(folder, key, uploads)
    record.update(id=folder.name, created=datetime.now(UTC).isoformat(), status="queued")
    save(folder, record)
    return record


def train(record):
    folder = RUNS / record["id"]
    record["status"] = "running"
    save(folder, record)
    try:
        with (folder / "worker.log").open("w") as log:
            subprocess.run(
                [
                    sys.executable,
                    "-I",
                    "-X",
                    "utf8",
                    str(Path(__file__).with_name("worker.py")),
                    record["device"],
                    record["notebook"],
                ],
                cwd=folder,
                env=dict(
                    os.environ,
                    OMP_NUM_THREADS="1",
                    OPENBLAS_NUM_THREADS="1",
                    MKL_NUM_THREADS="1",
                    MPLBACKEND="Agg",
                    CUDA_VISIBLE_DEVICES="",
                ),
                stdout=log,
                stderr=subprocess.STDOUT,
                timeout=3600,
                check=True,
            )
        result = json.loads((folder / "scores.json").read_text())
        exports = sorted(folder.glob("runs/*_verilog_a/*.va"))
        if not exports or not result["metrics"]:
            raise ValueError("Missing metrics or exports")
        record.update(
            result,
            status="complete",
            files=[p.name for p in exports + sorted(folder.glob("plot-*.png"))]
            + ["executed.ipynb", "record.json"],
        )
    except subprocess.TimeoutExpired:
        record.update(status="failed", error="Training exceeded one hour.")
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        tail = (folder / "worker.log").read_text().splitlines()
        record.update(
            status="failed",
            error=(tail[-1][:220] if tail else str(exc))
            + " Check sweep coverage and units against the template.",
        )
    save(folder, record)
    if record["status"] == "complete" and shutil.which("openvaf") and shutil.which("ngspice"):
        # Optional verification runs outside the training process. Preserve the
        # completed experiment even if the simulator is missing or fails.
        with spice_lock, (folder / "spice.log").open("w") as log:
            try:
                subprocess.run(
                    [sys.executable, "-m", "neuralcompact.spice.notebooks", record["id"]],
                    cwd=ROOT,
                    stdout=log,
                    stderr=subprocess.STDOUT,
                    timeout=1800,
                    check=False,
                )
            except (OSError, subprocess.TimeoutExpired) as exc:
                print(exc, file=log)
    return record


if __name__ == "__main__":
    from concurrent.futures import ThreadPoolExecutor

    with ThreadPoolExecutor(3) as pool:
        for r in pool.map(train, [create(k, {}) for k in BOOKS]):
            print(r["device"], r["status"], r.get("error", r.get("metrics")), flush=True)
