"""ngspice vs Python DC comparison for an exported Verilog-A model.

Compiles the module with OpenVAF, drives its terminals with ideal voltage sources in an
ngspice ``.dc`` sweep, reads back the source currents and compares them with
:func:`numpy_predict` at the same bias points. Where ``export.parity.check_parity`` checks the
generated *text*, this checks what the simulator actually computes from the compiled model.

Supported devices: every input is a terminal voltage against one shared reference node
(e.g. ``V(g,s)``, ``V(d,s)``), at most two inputs (``.dc`` sweeps two sources), and each static
current output flows from a driven terminal into the reference (e.g. ``I(d,s) <+``). Anything
else (internal state nodes, as in the RRAM template) is reported as ``skipped``.
"""

from __future__ import annotations

import re
import subprocess
import tempfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np

from neuralcompact.inference import numpy_predict
from neuralcompact.spice.convergence import _tool, compile_osdi

# ngspice stops Newton at reltol=1e-3 by default, which alone moves the read-back current by
# ~1e-4 of its peak; tight tolerances make the comparison measure the model, not the solver.
OPTIONS = ".option reltol=1e-9 abstol=1e-20 vntol=1e-12"

_V = re.compile(r"^\s*V\(\s*(\w+)\s*,\s*(\w+)\s*\)\s*$")
_I = re.compile(r"^\s*I\(\s*(\w+)\s*,\s*(\w+)\s*\)\s*<\+\s*$")


def _skip(reason: str) -> dict[str, Any]:
    return {"check": "spice_dc_parity", "status": "skipped", "reason": reason}


def spice_dc_parity(va_text: str, params: dict[str, Any], input_names: list[str],
                    output_names: list[str], export_cfg: dict[str, Any],
                    sweep: dict[str, list[float]], rtol: float = 1e-6,
                    timeout: float = 120.0,
                    predict: Callable[[np.ndarray], np.ndarray] | None = None) -> dict[str, Any]:
    """``sweep`` maps each input to ``[start, stop, points]`` (the template's ``data.sweep``).

    ``predict`` (X[N, inputs] -> currents[N, outputs]) replaces ``numpy_predict(params)`` for
    models trained outside this pipeline, e.g. a notebook model (see ``verify_external``).

    Error per output = max |I_spice - I_python| / peak |I_python|, the same measure as
    ``check_parity``, so tiny off-state currents don't inflate it.
    """
    # Work out which node each input drives and which source measures each current.
    drive, refs = {}, set()
    for name in input_names:
        m = _V.match(export_cfg["inputs"][name])
        if not m:
            return _skip(f"input {name} is not a terminal voltage")
        drive[name] = m.group(1)
        refs.add(m.group(2))
    if len(refs) != 1 or not 1 <= len(input_names) <= 2:
        return _skip("needs 1-2 inputs against one shared reference node")
    ref = refs.pop()
    measured = {}
    for j, name in enumerate(output_names):
        m = _I.match(export_cfg["contributions"].get(name, ""))
        if m and m.group(2) == ref and m.group(1) in drive.values():
            measured[name] = (j, m.group(1))
    if not measured or any(n not in sweep for n in input_names):
        return _skip("no static current output on a driven terminal, or no sweep")

    openvaf, ngspice = _tool("OPENVAF_BIN", "openvaf"), _tool("NGSPICE_BIN", "ngspice")
    if not openvaf or not ngspice:
        missing = [n for n, p in (("openvaf", openvaf), ("ngspice", ngspice)) if not p]
        return _skip(f"not installed: {', '.join(missing)}")

    sources = [f"v_{drive[n]} {drive[n]} 0 0" for n in input_names]
    dc = []
    for n in input_names:
        start, stop, points = sweep[n]
        dc.append(f"v_{drive[n]} {start} {stop} {(stop - start) / (int(points) - 1)}")
    vecs = [f"v({drive[n]})" for n in input_names] + [f"i(v_{t})" for _, t in measured.values()]
    ports = " ".join("0" if p == ref else p for p in export_cfg["ports"])

    osdi, comp_log = compile_osdi(va_text, openvaf)
    if osdi is None:
        return {"check": "spice_dc_parity", "status": "failed", "stage": "compile",
                "passed": False, "log": comp_log[-2000:]}
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "dc.txt"
        cir = Path(tmp) / "dc.cir"
        cir.write_text("\n".join([
            "* neuralcompact DC parity", OPTIONS,
            ".control", f"pre_osdi {osdi.as_posix()}", ".endc",
            f".model dut {export_cfg.get('module', 'nc_device')}",
            *sources,
            f"N1 {ports} dut",
            ".control",
            f"dc {' '.join(dc)}",
            "set wr_singlescale", "set wr_vecnames", "option numdgt=15",
            f"wrdata {out.as_posix()} {' '.join(vecs)}",
            ".endc", ".end", ""]))
        sim = subprocess.run([ngspice, "-b", str(cir)], capture_output=True, text=True, check=False,
                             timeout=timeout)
        if sim.returncode != 0 or not out.exists():
            return {"check": "spice_dc_parity", "status": "failed", "stage": "simulate",
                    "passed": False, "log": (sim.stdout + sim.stderr)[-2000:]}
        table = np.loadtxt(out, skiprows=1, ndmin=2)

    # Columns: sweep scale, then vecs in order. Read the bias back rather than trusting the grid.
    X = table[:, 1:1 + len(input_names)]
    y_py = np.asarray((predict or numpy_predict(params))(X), dtype=float).reshape(len(X), -1)
    errors = {}
    for k, (name, (j, _)) in enumerate(measured.items()):
        i_spice = -table[:, 1 + len(input_names) + k]  # source current is + into its + node
        scale = max(float(np.max(np.abs(y_py[:, j]))), np.finfo(float).tiny)
        errors[name] = float(np.max(np.abs(i_spice - y_py[:, j])) / scale)
    ok = all(np.isfinite(e) and e <= rtol for e in errors.values())
    return {"check": "spice_dc_parity", "status": "passed" if ok else "failed", "passed": ok,
            "max_rel_error": errors, "rtol": rtol, "n_points": len(X), "spice_options": OPTIONS}
