"""One command for a trained run: Verilog-A export -> OpenVAF -> parity checks -> SPICE benchmark.

    python -m neuralcompact.spice.verify_run <run_id> --repeats 10 --scenarios 50

Re-exports the run's ``model.json`` with the current exporter (so a new exporter is checked
too), then writes everything to a new folder ``runs/verify-<run_id>-<time>/``:

    model.va             the fresh export
    parity_report.json   Verilog-A text vs numpy, and compiled model in ngspice vs numpy
    spice_report.json    speed/convergence vs BSIM-CMG (see neuralcompact.spice.benchmark)

The run's own folder is never modified (runs are write-once). OpenVAF compiles the model once;
the parity check and the benchmark share the compiled .osdi.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime

import numpy as np

from neuralcompact import runs
from neuralcompact.export.parity import check_parity
from neuralcompact.export.verilog_a import to_verilog_a
from neuralcompact.spice import benchmark
from neuralcompact.spice.dc_parity import spice_dc_parity
from neuralcompact.templates import get_template


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("run_id")
    ap.add_argument("--repeats", type=int, default=10)
    ap.add_argument("--scenarios", type=int, default=50)
    ap.add_argument("--bsimcmg-osdi", default=os.environ.get("BSIMCMG_OSDI"))
    ap.add_argument("--card", default=os.environ.get("BSIMCMG_MODELCARD"))
    ap.add_argument("--skip-benchmark", action="store_true", help="parity checks only")
    a = ap.parse_args(argv)
    if not a.skip_benchmark and (not a.bsimcmg_osdi or not a.card):
        ap.error("benchmark needs --bsimcmg-osdi and --card (or BSIMCMG_OSDI / "
                 "BSIMCMG_MODELCARD), or pass --skip-benchmark")

    record = runs.get_run(a.run_id)
    run_dir = runs.runs_dir() / a.run_id
    params = json.loads((run_dir / "model.json").read_text())
    tpl = get_template(record["template"])
    export_cfg = tpl.spec.get("export")
    if not export_cfg or record["config"]["model"].get("type") in ("poly_ridge", "lgbm"):
        raise SystemExit(f"run {a.run_id} has no Verilog-A export (classical baseline or no "
                         "export section in its template)")

    out = runs.runs_dir() / f"verify-{a.run_id}-{datetime.now():%Y%m%d-%H%M%S}"
    out.mkdir(parents=True)
    va = to_verilog_a(params, tpl.inputs, tpl.outputs, export_cfg)
    (out / "model.va").write_text(va)

    sweep = tpl.spec["data"].get("sweep", {})
    axes = [np.linspace(*sweep[n][:2], int(sweep[n][2])) for n in tpl.inputs]
    X = np.stack([g.ravel() for g in np.meshgrid(*axes, indexing="ij")], 1)
    parity = {"run_id": a.run_id, "template": record["template"],
              "verilog_a_parity": check_parity(params, tpl.inputs, tpl.outputs, export_cfg, X,
                                               va_text=va),
              "spice_dc_parity": spice_dc_parity(va, params, tpl.inputs, tpl.outputs,
                                                 export_cfg, sweep)}
    (out / "parity_report.json").write_text(json.dumps(parity, indent=2))
    text_ok = parity["verilog_a_parity"]["passed"]
    spice = parity["spice_dc_parity"]
    print(f"Verilog-A text parity: {'PASS' if text_ok else 'FAIL'} "
          f"{parity['verilog_a_parity']['max_rel_error']}")
    print(f"ngspice DC parity:     {spice['status'].upper()} "
          f"{spice.get('max_rel_error', spice.get('reason', ''))}")

    if not a.skip_benchmark:
        benchmark.main(["--run", str(run_dir), "--va", str(out / "model.va"), "--out", str(out),
                        "--bsimcmg-osdi", a.bsimcmg_osdi, "--card", a.card,
                        "--repeats", str(a.repeats), "--scenarios", str(a.scenarios)])
    print(f"reports in {out}")
    return 0 if text_ok and spice["status"] != "failed" else 1


if __name__ == "__main__":
    sys.exit(main())
