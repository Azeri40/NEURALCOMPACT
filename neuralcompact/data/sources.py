"""Shared data-source helpers: CSV datasets and ngspice batch sweeps."""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from pathlib import Path

import numpy as np


def load_csv(path: Path, columns: list[str]) -> dict[str, np.ndarray]:
    """Load named columns from a CSV with a header row."""
    data = np.genfromtxt(path, delimiter=",", names=True, dtype=float)
    missing = [c for c in columns if c not in data.dtype.names]
    if missing:
        raise KeyError(f"{path}: missing columns {missing}; has {data.dtype.names}")
    return {c: np.asarray(data[c]) for c in columns}


def ngspice_available() -> bool:
    return shutil.which(os.environ.get("NGSPICE_BIN", "ngspice")) is not None


def run_ngspice(netlist: str, wrdata_vectors: list[str], timeout: float = 300.0) -> np.ndarray:
    """Run a netlist in ngspice batch mode and return the written vectors as columns.

    The netlist must contain the token ``{OUTFILE}`` inside a ``.control`` block, e.g.::

        .control
        dc vg 0 0.8 0.01 vd 0.05 0.8 0.75
        wrdata {OUTFILE} i(vd)
        .endc

    ngspice's ``wrdata`` writes (x, y) pairs per vector; this returns ``x`` followed by every
    ``y`` column, shape ``(n_points, 1 + len(wrdata_vectors))``.
    """
    if not ngspice_available():
        raise RuntimeError("ngspice not found; install it or set NGSPICE_BIN")
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "out.dat"
        cir = Path(tmp) / "sweep.cir"
        cir.write_text(netlist.replace("{OUTFILE}", str(out)))
        proc = subprocess.run([os.environ.get("NGSPICE_BIN", "ngspice"), "-b", str(cir)],
                              capture_output=True, text=True, timeout=timeout)
        if proc.returncode != 0 or not out.exists():
            raise RuntimeError(f"ngspice failed:\n{proc.stdout[-2000:]}\n{proc.stderr[-2000:]}")
        raw = np.loadtxt(out, ndmin=2)
    # wrdata layout: x y1 x y2 x y3 ...
    cols = [raw[:, 0]] + [raw[:, 2 * k + 1] for k in range(len(wrdata_vectors))]
    return np.stack(cols, axis=1)
