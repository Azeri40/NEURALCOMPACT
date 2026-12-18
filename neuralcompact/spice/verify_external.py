"""Verify a 3-terminal FET model trained *outside* this pipeline (e.g. a notebook) in ngspice.

    python -m neuralcompact.spice.verify_external --va model.va --predict my_predict.py:predict
        [--vgs 0 0.8 81] [--vds -0.2 0.8 101] [--skip-benchmark] [--repeats 10 --scenarios 50]

``verify_run`` needs a run folder with ``model.json`` from our exporter. A notebook model has its
own Verilog-A and its own PyTorch class, so this takes both directly:

* ``--va``: the model's Verilog-A file, a module with ports ``(d, g, s)`` whose drain current is
  contributed as ``I(d, s) <+``. Any ``ddt()`` charge terms are zero at DC, so they don't matter.
* ``--predict``: ``file.py:function``; the function takes ``X`` (N x 2 float64, columns Vgs, Vds
  in volts) and returns the drain current in amperes (N values). Typically it loads the checkpoint
  and calls the model in float64.

It runs the same ngspice-vs-Python DC check as ``verify_run`` and, unless ``--skip-benchmark``, the
same speed/convergence benchmark against BSIM-CMG. Reports go to a new folder
``runs/verify-ext-<module>-<time>/``. Nothing else is written.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import re
import sys
from datetime import datetime
from pathlib import Path

from neuralcompact.spice import benchmark
from neuralcompact.spice.dc_parity import spice_dc_parity

INPUTS = ["vgs", "vds"]
OUTPUTS = ["ids"]


def load_predict(spec: str):
    """``path/to/file.py:function`` -> the function."""
    path, _, name = spec.rpartition(":")
    if not path or not name:
        raise SystemExit(f"--predict must be file.py:function, got {spec!r}")
    mod_spec = importlib.util.spec_from_file_location("nc_external_predict", path)
    mod = importlib.util.module_from_spec(mod_spec)
    mod_spec.loader.exec_module(mod)
    return getattr(mod, name)


def export_cfg_for(va_text: str) -> dict:
    """The fixed (d, g, s) terminal mapping, with the module name read from the file."""
    m = re.search(r"^\s*module\s+(\w+)\s*\(([^)]*)\)", va_text, re.MULTILINE)
    if not m:
        raise SystemExit("no `module name(ports)` line in the Verilog-A file")
    ports = [p.strip() for p in m.group(2).split(",")]
    if sorted(ports) != ["d", "g", "s"]:
        raise SystemExit(f"expected ports d, g, s; got {ports}")
    return {"module": m.group(1), "ports": ports,
            "inputs": {"vgs": "V(g,s)", "vds": "V(d,s)"}, "contributions": {"ids": "I(d,s) <+"}}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--va", required=True, type=Path)
    ap.add_argument("--predict", required=True, help="file.py:function (see module docstring)")
    ap.add_argument("--vgs", nargs=3, type=float, default=[0.0, 0.8, 81],
                    metavar=("START", "STOP", "POINTS"))
    ap.add_argument("--vds", nargs=3, type=float, default=[-0.2, 0.8, 101],
                    metavar=("START", "STOP", "POINTS"))
    ap.add_argument("--rtol", type=float, default=1e-6)
    ap.add_argument("--repeats", type=int, default=10)
    ap.add_argument("--scenarios", type=int, default=50)
    ap.add_argument("--bsimcmg-osdi", default=os.environ.get("BSIMCMG_OSDI"))
    ap.add_argument("--card", default=os.environ.get("BSIMCMG_MODELCARD"))
    ap.add_argument("--skip-benchmark", action="store_true", help="DC parity only")
    a = ap.parse_args(argv)
    if not a.skip_benchmark and (not a.bsimcmg_osdi or not a.card):
        ap.error("benchmark needs --bsimcmg-osdi and --card (or BSIMCMG_OSDI / "
                 "BSIMCMG_MODELCARD), or pass --skip-benchmark")

    va_text = a.va.read_text()
    cfg = export_cfg_for(va_text)
    predict = load_predict(a.predict)
    sweep = {"vgs": a.vgs, "vds": a.vds}
    parity = spice_dc_parity(va_text, {}, INPUTS, OUTPUTS, cfg, sweep, rtol=a.rtol,
                             predict=predict)

    out = Path("runs") / f"verify-ext-{cfg['module']}-{datetime.now():%Y%m%d-%H%M%S}"
    out.mkdir(parents=True)
    report = {"va": str(a.va), "va_sha256": hashlib.sha256(a.va.read_bytes()).hexdigest(),
              "module": cfg["module"], "predict": a.predict, "sweep": sweep,
              "spice_dc_parity": parity}
    (out / "parity_report.json").write_text(json.dumps(report, indent=2))
    print(f"ngspice DC parity: {parity['status'].upper()} "
          f"{parity.get('max_rel_error', parity.get('reason', ''))}")

    if not a.skip_benchmark:
        benchmark.main(["--run", str(out), "--va", str(a.va), "--out", str(out),
                        "--bsimcmg-osdi", a.bsimcmg_osdi, "--card", a.card,
                        "--repeats", str(a.repeats), "--scenarios", str(a.scenarios)])
    print(f"reports in {out}")
    return 0 if parity["status"] == "passed" else 1


if __name__ == "__main__":
    sys.exit(main())
