"""SPICE convergence + runtime benchmark for an exported Verilog-A model.

Flow: Verilog-A --(OpenVAF)--> .osdi --(ngspice, `pre_osdi`)--> run the template's testbench
netlist, record wall time, Newton iterations and whether the analysis converged.

Both tools are optional: when either is missing the check is reported as ``skipped`` so the
rest of the benchmark still runs (e.g. on the cheap web host).
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path


def _tool(env: str, default: str) -> str | None:
    return shutil.which(os.environ.get(env, default))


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

    with tempfile.TemporaryDirectory() as tmp:
        va = Path(tmp) / "model.va"
        va.write_text(verilog_a)
        comp = subprocess.run([openvaf, str(va)], capture_output=True, text=True, timeout=timeout)
        osdi = va.with_suffix(".osdi")
        if comp.returncode != 0 or not osdi.exists():
            return {"check": "spice_convergence", "status": "failed", "stage": "compile",
                    "log": (comp.stdout + comp.stderr)[-2000:]}
        cir = Path(tmp) / "tb.cir"
        cir.write_text(testbench.replace("{OSDI}", str(osdi)))
        t0 = time.perf_counter()
        sim = subprocess.run([ngspice, "-b", str(cir)], capture_output=True, text=True,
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
