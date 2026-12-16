"""Build the BSIM-CMG reference dataset for the FinFET template (ASAP7 7 nm n-FinFET card).

Recipe follows Novkin & Amrouch 2025 (Adv. Intell. Syst., "Dual Neural Network Framework with
SPICE Integration"): Vgs and Vds 0-0.8 V in 10 mV steps, T = 0-100 degC in 25 degC steps,
several geometries (L 18-34 nm, HFIN 30-50 nm, EOT 0.9-1.1 nm), test geometries unseen in
training. Their data is not public, so this regenerates it with ngspice + BSIM-CMG (OSDI).

Outputs (data/ is next to this script):
  raw/bsimcmg_asap7/finfet_bsimcmg.csv.gz   every geometry x temperature (git-ignored, large)
  raw/bsimcmg_asap7/meta.json               tools, card hash, grid, geometries, dataset hash
  finfet.csv                                nominal device at 25 degC, read by `--source dataset`

Usage (paths can also come from env BSIMCMG_OSDI / BSIMCMG_MODELCARD; NGSPICE_BIN picks the
console ngspice build on Windows):
  python device_templates/finfet/data/make_bsimcmg_dataset.py --osdi bsimcmg.osdi \
      --modelcard 7nm_TT_160803.pm [--quick]
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import itertools
import json
import os
import subprocess
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2]))  # repo root, as in scripts/check_environment.py
from neuralcompact.templates.registry import get_template

COLUMNS = ["vgs", "vds", "ids", "qg", "qd", "qs", "temp_c", "L_nm", "nfin", "hfin_nm", "eot_nm"]
NOMINAL = {"L_nm": 21.0, "hfin_nm": 32.0, "eot_nm": 1.0}  # ASAP7 card values (l, hfin, eot)

# Train: a full factorial over the paper's ranges plus the ASAP7 nominal device.
# Test: interior points not used in training, to check interpolation to unseen geometries.
TRAIN = [dict(zip(NOMINAL, g)) for g in itertools.product(
    [18.0, 21.0, 26.0, 30.0, 34.0], [30.0, 40.0, 50.0], [0.9, 1.0, 1.1])] + [NOMINAL]
TEST = [{"L_nm": 20.0, "hfin_nm": 35.0, "eot_nm": 0.95}, {"L_nm": 24.0, "hfin_nm": 45.0, "eot_nm": 1.05},
        {"L_nm": 28.0, "hfin_nm": 35.0, "eot_nm": 1.05}, {"L_nm": 32.0, "hfin_nm": 45.0, "eot_nm": 0.95}]
TEMPS = [0.0, 25.0, 50.0, 75.0, 100.0]
SOLVER_LADDER = ["abstol=1e-15 gmin=1e-15", "abstol=1e-14 gmin=1e-15", "abstol=1e-13"]


def sha256(path: str | Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def write_csv(path: Path, rows: np.ndarray, extra: list[tuple[str, list[str]]] = ()) -> None:
    opener = gzip.open if path.suffix == ".gz" else open
    names = COLUMNS[: rows.shape[1]] + [n for n, _ in extra]
    with opener(path, "wt", newline="") as f:
        f.write(",".join(names) + "\n")
        for k, r in enumerate(rows):
            f.write(",".join(f"{v:.10e}" for v in r) + "".join(f",{col[k]}" for _, col in extra) + "\n")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--osdi", default=os.environ.get("BSIMCMG_OSDI"))
    ap.add_argument("--modelcard", default=os.environ.get("BSIMCMG_MODELCARD"))
    ap.add_argument("--flavor", default="nmos_rvt", help="ASAP7 model: nmos_lvt/rvt/slvt/sram")
    ap.add_argument("--nfin", type=int, default=3)
    ap.add_argument("--quick", action="store_true", help="nominal + 1 test geometry, 25 degC only")
    ap.add_argument("--out", type=Path, default=HERE / "raw" / "bsimcmg_asap7")
    args = ap.parse_args()
    if not args.osdi or not args.modelcard:
        ap.error("need --osdi and --modelcard (or env BSIMCMG_OSDI / BSIMCMG_MODELCARD)")

    tpl = get_template("finfet")
    vg = np.round(np.arange(0, 81) * 0.01, 6)  # 0..0.8 V, 10 mV
    vd = vg.copy()
    train, test, temps = (([NOMINAL], TEST[:1], [25.0]) if args.quick else (TRAIN, TEST, TEMPS))

    blocks, geo_ids, splits, fallbacks = [], [], [], []
    for split, geoms in (("train", train), ("test", test)):
        for g, t in itertools.product(geoms, temps):
            opts = {"osdi": args.osdi, "modelcard": args.modelcard, "flavor": args.flavor,
                    "nfin": args.nfin, "temp_c": t, "timeout_s": 60.0, **g}
            # A few cold, long devices make ngspice's Newton solver stall at the tightest
            # tolerances; fall back to looser ones and record which devices needed it.
            for spice_opts in SOLVER_LADDER:
                try:
                    X, Y = tpl._ngspice(vg, vd, {**opts, "spice_options": spice_opts})
                    break
                except subprocess.TimeoutExpired:
                    print(f"  ngspice stalled with '{spice_opts}', trying the next setting")
            else:
                raise RuntimeError(f"ngspice stalled at every setting for {g} at {t} degC")
            if spice_opts != SOLVER_LADDER[0]:
                fallbacks.append({**g, "temp_c": t, "spice_options": spice_opts})
            if len(X) != len(vg) * len(vd) or not np.isfinite(Y).all():
                raise RuntimeError(f"incomplete or non-finite sweep for {g} at {t} degC")
            cond = [t, g["L_nm"], args.nfin, g["hfin_nm"], g["eot_nm"]]
            blocks.append(np.hstack([X, Y, np.tile(cond, (len(X), 1))]))
            gid = f"L{g['L_nm']:g}_H{g['hfin_nm']:g}_E{g['eot_nm']:g}"
            geo_ids += [gid] * len(X)
            splits += [split] * len(X)
            print(f"{split:5s} {gid:16s} {t:5.1f} degC  {len(X)} points")
    rows = np.vstack(blocks)

    args.out.mkdir(parents=True, exist_ok=True)
    full = args.out / "finfet_bsimcmg.csv.gz"
    write_csv(full, rows, [("geometry_id", geo_ids), ("split", splits)])
    nominal = ((rows[:, 6] == 25.0) & (rows[:, 7] == NOMINAL["L_nm"])
               & (rows[:, 9] == NOMINAL["hfin_nm"]) & (rows[:, 10] == NOMINAL["eot_nm"]))
    try:
        write_csv(HERE / "finfet.csv", rows[nominal, :6])
    except PermissionError:  # e.g. the file is open in Excel
        raise SystemExit(f"{HERE / 'finfet.csv'} is locked (open in another program?); close it "
                         "and rerun. The full dataset was written to " + str(full)) from None

    ngspice = os.environ.get("NGSPICE_BIN", "ngspice")
    version = subprocess.run([ngspice, "--version"], check=False, capture_output=True, text=True,
                             timeout=30).stdout.strip().splitlines()
    meta = {
        "description": "ASAP7 n-FinFET BSIM-CMG DC sweeps (ids in A, charges in C), ngspice + OSDI",
        "recipe": "Novkin & Amrouch 2025, Adv. Intell. Syst. (grid, temperatures, geometry ranges)",
        "modelcard": {"file": Path(args.modelcard).name, "sha256": sha256(args.modelcard),
                      "flavor": args.flavor,
                      "card_params": tpl.spec["data"]["sources"]["ngspice"]["defaults"]["card_params"],
                      "license": "ASAP7 PDK, BSD-3-Clause (Clark et al. 2016)"},
        "osdi": {"file": Path(args.osdi).name, "sha256": sha256(args.osdi),
                 "source": "BSIM-CMG 111 Verilog-A (dwarning/VA-Models), compiled with OpenVAF",
                 "license": "BSIM-CMG, UC Berkeley BSIM license (see its LICENSE.txt)"},
        "ngspice_version": next((ln.strip("* ") for ln in version if "ngspice" in ln), "unknown"),
        "grid": {"vgs": [0.0, 0.8, 0.01], "vds": [0.0, 0.8, 0.01]},
        "temps_c": temps, "nfin": args.nfin,
        "spice_options": SOLVER_LADDER[0], "solver_fallbacks": fallbacks,
        "geometries": {"train": train, "test": test},
        "rows": len(rows), "nominal_rows": int(nominal.sum()),
        "sha256": {"finfet_bsimcmg.csv.gz": sha256(full), "finfet.csv": sha256(HERE / "finfet.csv")},
    }
    (args.out / "meta.json").write_text(json.dumps(meta, indent=2))
    print(f"wrote {len(rows)} rows to {full} and {int(nominal.sum())} to {HERE / 'finfet.csv'}")


if __name__ == "__main__":
    main()
