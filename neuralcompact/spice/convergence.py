"""SPICE convergence + runtime benchmark for an exported Verilog-A model.

Flow: Verilog-A --(OpenVAF)--> .osdi --(ngspice, `pre_osdi`)--> run the template's testbench
netlist, record wall time, Newton iterations and whether the analysis converged.

Both tools are optional: when either is missing the check is reported as ``skipped`` so the
rest of the benchmark still runs (e.g. on the cheap web host).
"""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path


def _tool(env: str, default: str) -> str | None:
    return shutil.which(os.environ.get(env, default))


_OSDI_DIR: Path | None = None


def compile_osdi(verilog_a: str, openvaf: str, timeout: float = 900.0) -> tuple[Path | None, str]:
    """Compile once per distinct module text and reuse the .osdi: OpenVAF needs minutes for a
    3x64 network, and both SPICE checks compile the same model. Returns (osdi or None, log).

    The cache is a private per-process mkdtemp folder (mode 0700), never a shared path, so no
    other user can plant a library that ngspice would load."""
    global _OSDI_DIR
    if _OSDI_DIR is None:
        _OSDI_DIR = Path(tempfile.mkdtemp(prefix="neuralcompact-osdi-"))
    va = _OSDI_DIR / f"{hashlib.sha256(verilog_a.encode()).hexdigest()}.va"
    osdi = va.with_suffix(".osdi")
    if osdi.exists():
        return osdi, ""
    va.write_text(verilog_a)
    comp = subprocess.run([openvaf, str(va)], capture_output=True, text=True, timeout=timeout,
                          check=False)
    return (osdi if comp.returncode == 0 and osdi.exists() else None), comp.stdout + comp.stderr


def spice_convergence(verilog_a: str, testbench: str, timeout: float = 120.0) -> dict:
    """``testbench`` is a netlist with ``{OSDI}`` where the compiled model path goes, e.g.::

        .control
        pre_osdi {OSDI}
        .endc
        N1 d g s nc_finfet
        ...
    """
    openvaf, ngspice = _tool("OPENVAF_BIN", "openvaf"), _tool("NGSPICE_BIN", "ngspice")
    if not openvaf or not ngspice:
        missing = [n for n, p in (("openvaf", openvaf), ("ngspice", ngspice)) if not p]
        return {"check": "spice_convergence", "status": "skipped",
                "reason": f"not installed: {', '.join(missing)}"}

    osdi, comp_log = compile_osdi(verilog_a, openvaf)
    if osdi is None:
        return {"check": "spice_convergence", "status": "failed", "stage": "compile",
                "log": comp_log[-2000:]}
    with tempfile.TemporaryDirectory() as tmp:
        cir = Path(tmp) / "tb.cir"
        cir.write_text(testbench.replace("{OSDI}", str(osdi)))
        t0 = time.perf_counter()
        sim = subprocess.run([ngspice, "-b", str(cir)], capture_output=True, text=True, check=False,
                             timeout=timeout)
        wall = time.perf_counter() - t0

    log = sim.stdout + sim.stderr
    failed = sim.returncode != 0 or re.search(r"(?i)(timestep too small|no convergence|singular matrix)", log)
    iters = re.search(r"(?i)total iterations\s*=?\s*(\d+)", log)
    return {
        "check": "spice_convergence",
        "status": "failed" if failed else "passed",
        "passed": not failed,
        "wall_seconds": wall,
        "newton_iterations": int(iters.group(1)) if iters else None,
        "log_tail": log[-1500:] if failed else None,
    }
