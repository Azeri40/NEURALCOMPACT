# FinFET data

Put `finfet.csv` here (columns `vgs,vds,ids,qg,qd,qs`, SI units, header row) to use the
`dataset` source. Large raw dumps go in `data/raw/` (git-ignored). Commit a small sample
plus a script or link that fetches the rest.

For each dataset, record: source/publication, license, device geometry, temperature.

## BSIM-CMG reference dataset (ASAP7 n-FinFET)

`make_bsimcmg_dataset.py` simulates the ASAP7 7 nm n-FinFET with BSIM-CMG in ngspice and
writes the training data. It follows the recipe of Novkin & Amrouch 2025 (Adv. Intell. Syst.,
"Dual Neural Network Framework with SPICE Integration"); their data is not public.

| Item | Value |
|---|---|
| Model card | ASAP7 PDK r1p7, `models/hspice/7nm_TT_160803.pm`, `.model nmos_rvt` (Clark et al. 2016). BSD-3-Clause. |
| Device model | BSIM-CMG 111 Verilog-A (`dwarning/VA-Models`, `code/bsimcmg/vacode111`), compiled with OpenVAF to `bsimcmg.osdi`. UC Berkeley BSIM licence (its `LICENSE.txt`). |
| Simulator | ngspice 47 (OSDI), `abstol=1e-15` (the 1 pA default distorts the pA-level subthreshold currents). On Windows use the console build: `NGSPICE_BIN=ngspice_con`. |
| Bias grid | Vgs 0-0.8 V and Vds 0-0.8 V, both 10 mV (81 x 81 = 6,561 points per device and temperature) |
| Temperature | 0, 25, 50, 75, 100 degC |
| Geometry | NFIN = 3. Train: L {18, 21, 26, 30, 34} nm x HFIN {30, 40, 50} nm x EOT {0.9, 1.0, 1.1} nm, plus the ASAP7 nominal (L 21, HFIN 32, EOT 1.0). Test (unseen): 4 interior geometries, see `meta.json`. |
| Outputs | `ids` (A, current into the drain), `qg`, `qd`, `qs` (C, from the OSDI operating-point variables). Body charge `qb` is not stored, so `qg+qd+qs` is not exactly 0 (it is small next to `qg`). |
| Card changes | `type=1` instead of HSPICE `nmos level=72`; `igcmod=0` (gate tunnelling off, so `ids` is the channel current and is 0 at Vds = 0); `hfin`/`eot` replaced per geometry. The card is BSIM-CMG v107: v111 ignores `version`, `coremod`, `capmod`, `nseg`. |

Files written:
- `raw/bsimcmg_asap7/finfet_bsimcmg.csv.gz`: all devices and temperatures, with extra
  columns `temp_c, L_nm, nfin, hfin_nm, eot_nm, geometry_id, split` (git-ignored).
- `raw/bsimcmg_asap7/meta.json`: tool versions, card and OSDI SHA-256, grid, geometries,
  SHA-256 of the outputs.
- `finfet.csv`: the nominal device at 25 degC, used by `--source dataset` (git-ignored).

Build it (`--quick` does one train and one test device at 25 degC):

```bash
openvaf-r bsimcmg.va -o bsimcmg.osdi     # in the VA-Models vacode111 folder
export NGSPICE_BIN=ngspice_con BSIMCMG_OSDI=/path/bsimcmg.osdi BSIMCMG_MODELCARD=/path/7nm_TT_160803.pm
python device_templates/finfet/data/make_bsimcmg_dataset.py
python -m neuralcompact.pipeline finfet --source dataset     # or --source ngspice (simulates live)
```

To confirm with Tural (defaults chosen so the pipeline runs): the `nmos_rvt` flavour (vs
lvt/slvt), NFIN = 3, the geometry grid and test geometries, `igcmod=0`, using the v111
BSIM-CMG code with the v107 ASAP7 card, and whether the gate-tunnelling current should be
modelled instead of switched off.
