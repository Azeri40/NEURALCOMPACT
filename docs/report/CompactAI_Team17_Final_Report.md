# NeuralCompact (CompactAI) — Final Project Report

**Team 17 · AI Academy Deep Learning final project · Applied / Domain Research**

Tural Usubov (lead, device physics) · Əli Hüseynli (backend, UI) · Polad İbrahimli (models, training) · Samur Eyyubov (simulation, Verilog-A, SPICE) · Ruslan Sadıqov (agent, tracking, CI)

Date: 18 December 2026

> **How to read the numbers.** Every number in this report is copied from a saved artifact, and its source is given next to it: a notebook cell output (`<notebook>.ipynb`, cell N), a run folder (`runs/<run_id>/...`) or a verification report. Where no artifact exists the cell says `____` (not measured). Numbers from the literature are never presented as ours.

---

## 1. Summary

NeuralCompact asks one question: **can a small neural network replace a hand-written transistor (or memory device) model inside a circuit simulator, while still obeying basic device physics?**

A compact model is the formula a circuit simulator (SPICE) uses to compute a device's current from its terminal voltages. Industry models such as BSIM-CMG are thousands of lines of hand-derived physics. We train small neural networks on device data instead, build the physics rules into the network's structure, export the trained network as Verilog-A (the language simulators read), compile it, and check inside a real simulator (ngspice) that it gives the same answer as the Python model.

What the team delivered:

1. **Seven device notebooks** (Tural): physics-informed networks for a gate-all-around FET (GAA, the final model), a 45 nm-family MOSFET, a thin-film transistor (TFT), an MTJ (magnetic memory), ReRAM, FeRAM and a GaN RF power amplifier. Each trains a base model, transfers it to new device variants with little data, and exports Verilog-A.
2. **A pipeline package** `neuralcompact` (Polad, Ruslan, Tural, Samur): device templates, curve-holdout splits, models M1–M5 (classical baselines, MLP, soft-PINN, hard-PCNN, Sobolev), physics checks, benchmarking, run records with run ids.
3. **Simulator integration** (Samur): ngspice 47 + OpenVAF-Reloaded toolchain, Verilog-A export, Python-vs-ngspice parity checks, a SPICE speed/convergence benchmark against BSIM-CMG with a 50-scenario stress set, and tools to verify notebook-trained models.
4. **Agents** (Ruslan, Əli): a tool-only agent over the pipeline (`backend/app/agent/`, Claude API, at most 12 tool rounds, every number checked against tool results) and a local lab assistant "Fizi" (Gemma via Ollama) that can retrain a notebook on an uploaded CSV.
5. **Backend, dashboard and local lab** (Əli): FastAPI with read-only results storage and provenance on every value, a Streamlit dashboard, a React device library / experiments / simulator site, backup.

Headline results (sources in the sections below):

| Result | Value | Source |
|---|---|---|
| GAA base model, held-out test log-RMSE | 0.0243 decades (R² 0.99972) | `PiMLP_GAA.ipynb`, cell 7 |
| GAA base model, max \|Ids(Vds = 0)\| | 0.0 A (exact by construction) | `PiMLP_GAA.ipynb`, cell 7 |
| GAA base Verilog-A in ngspice vs Python (DC) | PASS, max relative error 5.41e-09 over 8,181 bias points (limit 1e-6) | `runs/verify-ext-pimlp_gaa_base_Lg15_R3_tox1-20261218-194416/parity_report.json` |
| All 21 exported notebook variants in ngspice vs Python | 21/21 PASS, worst peak-normalised error 7.79e-08 (limit 1e-6) | `runs/spice-checks/summary.csv` (project rows) |
| GAA vs BSIM-CMG, 50-scenario stress set | neural 50/50 converged, BSIM-CMG 50/50 converged (seed 0) | `runs/verify-ext-pimlp_gaa_base_Lg15_R3_tox1-20261218-194416/spice_report.json` |

---

## 2. Problem and motivation

- Circuit designers simulate millions of transistors, and the simulator evaluates every transistor's compact model many times per time step. A model must be **accurate**, **smooth** (the simulator's Newton solver needs derivatives), **physically sensible** (no current at zero drain voltage, current flows the right way) and **fast**.
- Writing a physics-based compact model for a new device (GAA nanosheets, memristors, ferroelectrics) takes years. A neural network can learn the I–V behaviour from simulation or measurement data in minutes.
- Plain neural networks break physics: they can predict a small current at Vds = 0, wiggle between data points, or behave badly outside the training range, and then the circuit simulator fails to converge. Our approach is to **put the physics into the network's structure** (hard constraints), not only into the loss.
- Neural compact modelling itself is not new. Our contribution is the combination: standardised device templates with physics constraints, a reproducible workflow where every number is tied to a run, an agent that can only report recorded numbers, and automatic Verilog-A equivalence and SPICE tests built into the pipeline.

---

## 3. System architecture

```
user question ──► agent (tools only) ──► experiment config ──► device template
                                                                 │
          dataset (synthetic | BSIM-CMG via ngspice | TCAD / foundry CSV)
                                                                 │
                 curve-holdout split ──► training (M1–M5 / notebook models)
                                                                 │
                physics checks + figures of merit ──► benchmark report
                                                                 │
             Verilog-A export ──► OpenVAF ──► .osdi ──► ngspice parity + SPICE benchmark
                                                                 │
                       runs/<run_id>/ ──► API ──► dashboard / lab site / agent answer
```

Key design rules (`docs/architecture.md`):

- **The LLM never produces numbers.** The agent acts only through tools (`list_templates`, `describe_template`, `run_experiment`, `get_run`, `list_runs`); every answer is post-checked by `ungrounded_numbers()`, which flags any number that does not appear in a tool result.
- **Every experiment writes an immutable run record** (`runs/<id>/run.json`, plus `model.json`, `model.va`) with config, data source, metrics and timings, so anyone can re-run it.
- **Benchmarks take a plain `predict` function**, so any model (neural, baseline or a reference model) is scored by exactly the same code.

---

## 4. Data

| Device | Data file | Content | Source |
|---|---|---|---|
| GAA FET | `datasets/gaa/gaa_fet_tcad_data.csv` | 17 TCAD devices over geometry (Lg, R, tox) | `PiMLP_GAA.ipynb`, cell 3 |
| MOSFET 45 nm family | `datasets/mosfet_45nm/mosfet_mesd_multinode_iv_cv.csv` | 7 instances (45 nm tt/ff/ss/125 °C, 40, 15, 7 nm), I–V and C–V | `IV_curve_train_v3_45nmIV_transfer_Opt.ipynb`, cell 3 |
| TFT | `tft_iv_data.csv` | 6 devices (dies A1, B1; L = 5, 10, 20 µm) | `PiMLP_TFT.ipynb`, cell 3 |
| MTJ | `mtj_llgs_trajectories.csv`, `mtj_stochastic_switching.csv` | 18 trajectories, 9,600 switching events | `MTJ_NeuralODE_NormFlow.ipynb`, cell 3 |
| ReRAM | `reram_iv_data.csv` | 3 filament widths (5, 10, 15 nm), 205 points each | `PiRNN_final.ipynb`, cell 3 |
| FeRAM | `feram_hfo2_freq_data.csv` | 10 frequencies, 100–1000 Hz, 401 points each | `PiGRU_FeRAM.ipynb`, cell 3 |
| GaN RF PA | APA/DPA 200 MHz captures | I/Q samples, train/test split | `GaN_RF_TCN_FNO.ipynb`, cell 3 |
| n-FinFET (pipeline test template) | BSIM-CMG 111 + ASAP7 card via ngspice, or synthetic | DC sweeps | `neuralcompact/data/`, `device_templates/finfet/` |

There is no measured silicon in this project, so "accuracy" means agreement with the reference data (TCAD, foundry model or BSIM-CMG simulation).

GAA base device (Lg = 15 nm, R = 3 nm, tox = 1 nm) in the data: Ion = 23.62 µA, Ioff = 7.89e-10 A, Ion/Ioff = 2.99e+04 (`PiMLP_GAA.ipynb`, cell 3).

---

## 5. Models

### 5.1 Pipeline models (Polad, `neuralcompact/training/`)

| ID | Model | Physics handling |
|---|---|---|
| M1 | Polynomial ridge, LightGBM | none; accuracy references only, never exported |
| M2 | MLP (`CompactMLP`, asinh current transform) | optional hard zero at Ids(0, 0) |
| M3 | Soft-PINN | physics penalties in the loss (I(Vds = 0), symmetry, monotonicity) |
| M4 | **Hard-PCNN** | `Ids = Vds·exp(h_sym(Vgs, Vgd))`: zero current at Vds = 0, source–drain symmetry and correct sign hold exactly |
| M5 | Hard-PCNN + Sobolev loss | also fits gm and gds |

HP search and ablation tooling exist (`neuralcompact/experiments/`, `experiments/ablation_plan.yaml`, `experiments/hp_space.yaml`). These are part of the reusable pipeline; the final results in this report come from the device notebooks (Section 5.2).

### 5.2 Device notebooks (Tural): the final models

All notebooks follow the same recipe: (1) train a base model on one device, (2) evaluate on held-out data, (3) transfer to new devices with 50 % or 20 % of their data and compare with training from scratch on the same data, (4) export Verilog-A.

**Final model: `PiMLP_GAA`** (`PiMLP_GAA.ipynb`). A 6-input MLP (32-32-16, tanh and SiLU, 1,826 trainable parameters, cell 5). Inputs: Vgs, |Vds|, log(1 + |Vds|/0.05) and the normalised geometry (Lg, R, tox). Output:

`Ids = (R/3) · tanh(Vds / V_lin) · I0 · exp(log_g)`, with `log_g = 18·tanh(net/18) − 5`

Why this shape: `tanh(Vds/V_lin)` is exactly 0 at Vds = 0 and changes sign with Vds, so zero-bias current and current direction are right by construction. The network only learns a positive conductance-like factor `exp(log_g)`, and the soft bound `18·tanh(·/18)` keeps it finite and smooth without a hard clamp.

---

## 6. Results

### 6.1 GAA FET (final model), `PiMLP_GAA.ipynb`

Base device (15, 3, 1) nm, held-out test (cell 7): log-RMSE **0.0243 dec** (R² 0.99972), linear RMSE 0.151 µA (R² 0.99955), max |Ids(Vds = 0)| = 0.0 A.

Figures of merit, base device (cell 7):

| FoM | TCAD | PiMLP_GAA |
|---|---|---|
| Vth_sat | 0.1288 V | 0.1275 V |
| Vth_lin | 0.1300 V | 0.1260 V |
| SS | 61.52 mV/dec | 62.88 mV/dec |
| Ion | 23.62 µA | 23.50 µA |
| Ioff | 0.789 nA | 0.943 nA |
| DIBL | ____ | ____ |

Transfer to other geometries (cell 11, log-RMSE in decades, lower is better):

| Geometry (Lg, R, tox) nm | Zero-shot | Transfer 50 % | Scratch 50 % | Transfer 20 % | Scratch 20 % |
|---|---|---|---|---|---|
| (15, 2, 1) | 0.5815 | 0.0538 | 0.3242 | 0.0498 | 0.4779 |
| (15, 5, 1) | 0.3924 | 0.0201 | 0.8097 | 0.0207 | 0.7996 |
| (10, 5, 1.5) | 0.9943 | 0.0293 | 0.5424 | 0.0520 | 0.5640 |

Transfer learning ran across all 16 target geometries in 11.0 s on CPU (cell 9). In every row above, the transferred model with 20 % of the new device's data beats a model trained from scratch on the same data.

### 6.2 Other devices (full tables in the notebooks)

| Device / notebook | Base model | Transfer example | Source |
|---|---|---|---|
| MOSFET 45 nm (`PiMLP_CMOS`, 1,747 params) | log-RMSE 0.0322 dec (R² 0.99962); Cgg rel. error 1.87 %; max \|Ids(Vds = 0)\| = 0 A | 7 nm: transfer 50 % 0.0590 dec vs scratch 0.2667 | `IV_curve_train_v3_45nmIV_transfer_Opt.ipynb`, cells 5, 7, 9 |
| TFT (`PiMLP_TFT`, 2,354 params) | transfer-curve log-RMSE 0.3586 dec; output RMSE 0.219 µA (R² 0.9985) | B1 L = 5 µm: transfer 50 % 0.3331 vs scratch 1.3669 | `PiMLP_TFT.ipynb`, cells 5, 7, 11 |
| MTJ (spherical Neural ODE, 674 params) | unseen currents: mz R² 0.99081, R(t) R² 0.99233 (plain MLP R(t) R² 0.04552) | zero-shot D = 32 nm: R² 0.99372 | `MTJ_NeuralODE_NormFlow.ipynb`, cell 5 |
| ReRAM (`PiRNN`) | test log10-RMSE 0.2122 dec (R² 0.9699) | W = 15 nm: transfer 50 % 0.2067 vs scratch 0.4213 | `PiRNN_final.ipynb`, cells 9, 13 |
| FeRAM (`PiGRU`, 3,217 params) | P-RMSE 0.442 µC/cm² (R² 0.99913) | 1000 Hz: transfer 50 % P-R² 0.99949 vs scratch 0.60093 | `PiGRU_FeRAM.ipynb`, cells 7, 9, 13 |
| GaN RF PA (`PhaseEquivariantTCN`, 9,996 params) | test NMSE −30.33 dB, ACPR error 0.17 dB | DPA: transfer −26.06 dB vs scratch −19.04 dB | `GaN_RF_TCN_FNO.ipynb`, cells 5, 7 |

---

## 7. Simulation, Verilog-A export and SPICE verification (Samur Eyyubov)

This part decides whether a trained network is usable by circuit designers: it must run inside a real simulator and give the same numbers as in Python.

### 7.1 Toolchain

| Tool | Version | Role |
|---|---|---|
| ngspice | 47 (`ngspice_con`, console build) | circuit simulator; loads compiled models as OSDI plugins |
| OpenVAF-Reloaded | 20260616-101 (`openvaf-r`, OSDI 0.4) | compiles Verilog-A to a `.osdi` library |
| MSVC Build Tools 2022 | linker | needed by OpenVAF on Windows |
| BSIM-CMG | 111.2.1 Verilog-A, compiled to `bsimcmg.osdi` | industry reference FinFET model |
| ASAP7 card | `7nm_TT_160803.pm` (`nmos_rvt`), converted to ngspice syntax by `neuralcompact.spice.benchmark.asap7_to_ngspice` | 7 nm FinFET parameters (BSD-3) |

Setup, environment variables (`NGSPICE_BIN`, `OPENVAF_BIN`, `BSIMCMG_OSDI`, `BSIMCMG_MODELCARD`) and troubleshooting are in `docs/toolchain.md`, so another member can repeat everything.

### 7.2 What I built (`neuralcompact/spice/`, `neuralcompact/export/`)

| Module | What it does |
|---|---|
| `export/` (`to_verilog_a`) | writes the trained network as plain Verilog-A: every weight as a full-precision literal, input normalisation inside the module, no loops |
| `spice/convergence.py` | compile with OpenVAF, load in ngspice, run a testbench, report convergence and Newton iterations |
| `spice/dc_parity.py` | **parity check**: sweep the compiled model in ngspice over a bias grid and compare point by point with the Python model in float64; pass at max relative error ≤ 1e-6 |
| `spice/benchmark.py` | **SPICE benchmark**, neural model vs BSIM-CMG on the same netlists: DC Id–Vg (Vd = 0.05 and 0.7 V), DC Id–Vd (5 gate voltages), inverter (n-FET + 20 kΩ load, 1 fF) DC and transient, 11- and 21-stage ring oscillators; one cold run plus N repeats, median and IQR; plus a seeded **50-scenario stress set** (VDD 0.5–0.9 V, time step 0.5–5 ps, random start voltages, reltol 1e-3 or 1e-4) |
| `spice/verify_run.py` | one command for a pipeline run: export, compile, parity, benchmark |
| `spice/verify_external.py` | the same checks for a model trained outside the pipeline (a notebook): takes its own Verilog-A file and a `predict` function |
| `spice/notebooks.py` | checks every notebook export (all 7 devices) in ngspice with DC, AC and loaded-transient decks; writes `runs/spice-checks/` |

Convergence counts as success when ngspice exits cleanly, reports no "timestep too small", "no convergence" or "singular matrix", and the output contains no NaN. Every benchmark circuit also reports one behaviour number (Ion, inverter switch point, ring-oscillator frequency), so a model that is fast but wrong is visible.

### 7.3 Results on the final GAA model

Run `runs/verify-ext-pimlp_gaa_base_Lg15_R3_tox1-20261218-194416/`: `verify_external` on `pimlp_gaa_base_Lg15_R3_tox1.va` with checkpoint `pimlp_gaa_base.pt` (Verilog-A SHA-256 `f44b457ba206135c3c5e8b13b76944c82e38f6c4b0e968a6879af27745d2b86e`).

**DC parity, ngspice vs Python (float64): PASS**, max relative error **5.41e-09** over 8,181 bias points (Vgs 0–0.8 V × Vds −0.2–0.8 V, limit 1e-6; `parity_report.json`).

**Speed and convergence vs BSIM-CMG** (same netlists, options and machine; time in seconds, median and IQR of 10 repeats after one cold run; `spice_report.json`):

| Circuit | Neural converged | Neural time, median (IQR) s | BSIM-CMG converged | BSIM-CMG time, median (IQR) s | BSIM-CMG / neural time | Behaviour, neural vs BSIM-CMG |
|---|---|---|---|---|---|---|
| DC Id–Vg | 11/11 | 0.0374 (0.0095) | 11/11 | 0.0495 (0.0322) | 1.32 | – |
| DC Id–Vd | 11/11 | 0.0701 (0.0303) | 11/11 | 0.0868 (0.0190) | 1.24 | Ion 45.3 µA vs 106.0 µA |
| Inverter DC | 11/11 | 0.1252 (0.0744) | 11/11 | 0.0686 (0.0112) | 0.55 | switch point 0.438 V vs 0.420 V |
| Inverter transient | 11/11 | 0.4525 (0.6206) | 11/11 | 1.1023 (0.6572) | 2.44 | – |
| Ring oscillator, 11 stages | 11/11 | 2.419 (1.115) | 11/11 | 1.785 (0.651) | 0.74 | 2.94 GHz vs 3.06 GHz |
| Ring oscillator, 21 stages | 11/11 | 2.151 (0.551) | 11/11 | 1.998 (0.693) | 0.93 | 1.54 GHz vs 1.60 GHz |

Both models converged in every run (11/11 = 1 cold + 10 repeats). A ratio above 1 means the neural model was faster. The neural model was faster on the DC sweeps and the inverter transient and slower on the inverter DC and both ring oscillators, but the IQRs are large compared with most of the differences, so on this laptop the two models are in the same speed range rather than one being clearly faster. The behaviour numbers differ because the two models describe different devices (GAA vs ASAP7 FinFET, see Limitations). The benchmark's Ion is taken at Vg = Vd = 0.7 V (the benchmark VDD), which is not necessarily the bias the notebook uses for its Ion in Section 6.1, so do not compare those two values directly. ngspice 47, OpenVAF-Reloaded 20260616-101, ngspice default options for both, git `f83286a`.

**Stress set (50 seeded random scenarios):** neural 50/50 converged, BSIM-CMG 50/50 converged (seed 0)

### 7.4 All notebook exports in ngspice

From `runs/spice-checks/summary.csv` (project-trained variants, checked by `neuralcompact.spice.notebooks`): **21 of 21 variants PASS** at the limit of 1e-6 on max |difference| / peak |reference| per signal.

| Device | Variants | Test | Worst error | Check run |
|---|---|---|---|---|
| GAA | 3 | DC + AC + loaded transient | 7.06e-11 | `4596934b7fea4c05b6e35f88aa2f69cd` |
| MOSFET 45 nm family | 4 | DC + AC + loaded transient | 7.79e-08 | `5e4f3c5474834f68b15f73d05e493ef9` |
| TFT | 3 | DC + loaded transient | 4.56e-11 | `fad2a61cb23e44699e406f0229700a94` |
| MTJ | 1 | transient resistance at 2.1 and 3.0 Ic | 2.00e-09 | `1be928c09bc741bb89b48b48965cf57f` |
| ReRAM | 3 | sampled operating points | 6.54e-10 | `81fce6164b2440dcb2e018ba4295f1cf` |
| FeRAM | 2 | sampled operating points | 2.79e-11 | `e845d663cf9a4746822ebf769596dfb4` |
| GaN RF | 2 | sampled operating points | 6.71e-11 | `fd936443b7644b63bbd0697d277730a1` |

The same check on the original notebook outputs and on website-uploaded retraining runs also passes for every variant (same file, rows `originals` and `upload`).

### 7.5 Pipeline self-test (built-in template MLP)

`runs/verify-20261215-202141-7e5cec-20261217-022509/parity_report.json`: generated Verilog-A text vs Python passed at rtol 1e-9 on 1887 points; the compiled model in ngspice vs Python passed at rtol 1e-6 on 1887 points. This was a self-test of the whole chain (export, compile, parity, benchmark) on the pipeline's built-in FinFET template, before the notebook models were checked.

### 7.6 How to reproduce

```powershell
python -m neuralcompact.spice.verify_external --va runs/gaa_verilog_a/pimlp_gaa_base_Lg15_R3_tox1.va --predict gaa_predict.py:predict --repeats 10 --scenarios 50
python -m neuralcompact.spice.notebooks
```

`gaa_predict.py` loads `pimlp_gaa_base.pt` into the `PiMLP_GAA` class from the notebook and evaluates it in float64 at the base geometry (15, 3, 1) nm.

---

## 8. Agent, backend and user interface

### 8.1 Pipeline agent (Ruslan, `backend/app/agent/`)

- Model set by `NC_AGENT_MODEL` (Claude API), at most 12 tool rounds (`orchestrator.py`), tools only, no shell or file writes.
- Grounding in three layers: system prompt (copy numbers from tool results and cite the run id), immutable run records, and the `ungrounded_numbers()` post-check, whose result the API returns to the UI.
- Agent evaluation set (template selection, config arguments, rejection, clarification, ungrounded numbers): `____` (no saved evaluation run).

### 8.2 Local lab assistant "Fizi" (`backend/lab/app.py`)

- Runs Gemma (`gemma4:12b`) locally through Ollama. With an attached CSV it may call only `retrain_notebook`; otherwise only `get_experiment_results`. Any other tool request is rejected and no training starts. The system prompt forbids inventing scores, executions or simulator verification.
- Retraining runs copies of the registered notebook cells on CPU (one run at a time, one-hour limit). Weights, tables, plots and Verilog-A go to `runs/notebooks/<id>/`, and new runs are checked in ngspice automatically when the tools are installed.

### 8.3 Backend and dashboard (Əli)

From `docs/ali/verification_report.md` (team repository, 15 December 2026):

| Check | Result |
|---|---|
| `pytest --cov` | 313 passed |
| Coverage | backend/app 93.0 %, frontend 81.8 %, overall 83.0 % |
| Integration with the real pipeline and agent loop | 10 passed (each displayed value equals its place in `run.json`; a fake number is flagged as unverified) |
| API p95 latency (2 team runs) | /health 50.7, /runs 133.0, /runs/{id} 270.0, /metrics 293.1 ms (target < 300 ms) |

Read-only results storage rejects `..` and absolute paths; every displayed value carries its provenance; replay and off-server backup use hash manifests (ADR-001 to ADR-006 in `docs/decisions/`).

---

## 9. Testing and reproducibility

- CI (GitHub Actions) runs the CPU test suite on every pull request; notebook-lab tests skip when notebooks and data are not in the checkout.
- Exporter parity tests (toy network, hard-PCNN export, external models) run against ngspice/OpenVAF when installed and skip otherwise.
- Run ids, configs and data sources are stored with each run; the SPICE check summary stores the SHA-256 of every checked Verilog-A file.
- Independent re-run of 3 runs by another member (plan target ≤ 1 % difference): `____` (not done).

---

## 10. Limitations

1. **The GAA model has no built-in source–drain symmetry.** `PiMLP_GAA` guarantees zero current at Vds = 0 and the right current direction, but it uses Vgs (gate to source) and |Vds|, so swapping source and drain does not give exactly the mirrored current. The hard-PCNN (M4) guarantees this; the GAA model does not, so the Gummel symmetry test was not used as a pass criterion for it.
2. **The SPICE benchmark compares different devices.** BSIM-CMG uses the ASAP7 7 nm FinFET card; the neural model is a GAA device. The comparison shows simulator cost and robustness of the two model types, not accuracy on the same device.
3. **No measured silicon.** All accuracy numbers are agreement with TCAD, foundry-model or BSIM-CMG data.
4. **Small data.** One base device plus few-shot transfer; the GAA data has 17 geometries at one temperature.
5. **Stateful memory-device exports need a control deck.** ReRAM, FeRAM and GaN TCN models carry internal state; they pass sampled operating-point checks, but standalone transient simulation of these three is not supported.
6. **Not measured:** agent evaluation set, DIBL for GAA, independent reproduction runs (`____` above).
7. **Timing on one Windows laptop:** benchmark times are relative between the two models, not absolute.

---

## 11. Conclusion

Small physics-structured networks (roughly 700 to 10,000 parameters) fit seven very different devices, transfer to new device variants with 20–50 % of the data much better than training from scratch, and, most importantly for real use, run inside ngspice with the same numbers as in Python: all 21 exported notebook variants pass the 1e-6 parity limit, and the final GAA model matches Python to 5.41e-09 in ngspice over 8,181 bias points and converged in all 50 stress scenarios, like BSIM-CMG. The remaining work is the agent evaluation set, the GAA DIBL figure and independent reproduction runs.

---

## Appendix A. Defense Q&A, simulation and Verilog-A (Samur)

**1. What is Verilog-A and why export to it?**
It is the standard language for describing device models to circuit simulators. A model in Verilog-A can be used by any circuit designer in any simulator, not only in Python.

**2. What does OpenVAF do?**
It compiles the Verilog-A text into a binary plugin (`.osdi`) that ngspice loads at run time. It also generates the derivatives (gm, gds) automatically, which the simulator's Newton solver needs.

**3. What exactly is the parity check?**
I sweep gate and drain voltage over a grid in ngspice with the compiled model, evaluate the same points with the Python model in float64, and take the largest relative difference. It must be ≤ 1e-6. For the final GAA model it was 5.41e-09 (`runs/verify-ext-pimlp_gaa_base_Lg15_R3_tox1-20261218-194416`).

**4. Why is the error not exactly zero?**
The compiled code does the arithmetic in a different order than PyTorch, and ngspice solves the circuit iteratively to a tolerance. A difference near 1e-9 means the two agree to about nine significant digits.

**5. Why 1e-6 as the limit?**
It is far below the modelling error (the GAA fit error is about 0.02 decades, a few percent). If parity passes, every difference a designer sees comes from the model, not from the export.

**6. What does the SPICE benchmark measure, and why compare with BSIM-CMG?**
Simulation time (ngspice's own analysis time plus process wall time, median of 10 repeats) and convergence on DC sweeps, an inverter and 11/21-stage ring oscillators. BSIM-CMG is the industry-standard FinFET model, so it is the natural baseline for "is the neural model practical in a simulator".

**7. What does "converged" mean?**
ngspice finished without "timestep too small", "no convergence" or "singular matrix", and the output has no NaN. The stress set runs 50 randomised conditions (supply voltage, time step, start voltages, tolerance) to find cases where a model breaks.

**8. Why does smoothness matter?**
ngspice uses Newton's method, which relies on the derivative of the current. A model with kinks (ReLU, hard clamps) has jumping derivatives and makes Newton fail; that is why the models use tanh/SiLU and soft bounds.

**9. How do you know the exported file is the model you reported?**
The report stores the SHA-256 of the Verilog-A file, and the parity check compares that exact file with that exact checkpoint.

**10. What is the difference between `verify_run` and `verify_external`?**
`verify_run` exports a pipeline model itself and then checks it. `verify_external` takes a model trained elsewhere (the notebooks), its own Verilog-A file and a small `predict` function, and runs the same parity and benchmark checks.

**11. Is the speed comparison fair?**
Same netlists, same simulator options, same machine, and the cold first run is reported separately. The limitation is that the two models describe different devices (ASAP7 FinFET vs GAA), so it compares simulator cost, not accuracy.

**12. What would you do next?**
Build in source–drain symmetry for the GAA model, add a p-type GAA model for a real CMOS inverter, and run the parity test in CI on every pull request.

## Appendix B. Defense Q&A, project level

**1. What is new if neural compact models already exist?** Standardised device templates with built-in constraints, a reproducible workflow where every reported number has a run id, an agent that cannot report unrecorded numbers, and automatic Verilog-A equivalence and SPICE checks.

**2. How do you guarantee zero current at Vds = 0?** By construction: the output is multiplied by `tanh(Vds/V_lin)` (GAA) or by `Vds` (hard-PCNN), which is exactly zero there. The notebook measures max |Ids(Vds = 0)| = 0.0 A.

**3. Why measure error in the log domain?** The current spans many decades (Ion/Ioff about 3e4 for the GAA base device), so a linear error would ignore the subthreshold region; log-RMSE in decades weighs every decade equally.

**4. Why transfer learning?** New device variants are expensive to simulate. Starting from the base model, 20 % of a new device's data already beats training from scratch on the same data (Section 6.1).

**5. How does the agent avoid invented numbers?** It can only call tools; every number in its answer is checked against tool outputs, and unmatched numbers are flagged in the UI.

**6. What is the main weakness?** The final GAA model lacks source–drain symmetry, and there is no measured silicon (Section 10).
