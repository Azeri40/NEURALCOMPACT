# FinFET template

n-channel FinFET. The network maps **(Vgs, Vds) → (Ids, Qg, Qd, Qs)**.

## Data sources

| Source | Status | Notes |
|---|---|---|
| `synthetic` | working | EKV-style analytic device (n = 1.3, Vth0 = 0.30 V, DIBL via η = 0.05). For tests and demos; **not** a calibrated technology. |
| `ngspice` | **untested** | BSIM-CMG sweep through ngspice + OSDI. Compile the CMC BSIM-CMG Verilog-A with OpenVAF and pass `osdi=...`, `modelcard=...` as data options. See `netlists/bsimcmg_sweep.cir`. |
| `dataset` | working once data exists | `data/finfet.csv` with columns `vgs,vds,ids,qg,qd,qs` (SI units). |

## Physics constraints

- **Zero current at zero bias.** Built into the architecture (`hard_zero_outputs: [ids]`), so
  Ids(0, 0) = 0 exactly. A penalty is also configured. The benchmark also checks
  Ids(Vgs, Vds = 0) = 0 for every Vgs (`zero_current_at_zero_vds`).
- **Hard-PCNN (`model.type: pcnn_hard`).** Ids = Vds·exp(h_sym(Vgs, Vgd)) makes
  Ids(Vgs, 0) = 0, Gummel (source/drain) symmetry and Ids·Vds ≥ 0 exact by construction.
  Note: the `synthetic` device is *not* source/drain symmetric (its EKV formula is referenced
  to the source, with n ≠ 1 plus DIBL and CLM terms; about 7 % relative error in the Gummel
  test), so the symmetry check is not part of the pass/fail benchmark yet. BSIM-CMG is
  symmetric.
- **Smoothness penalty and model type.** The `smoothness` penalty (second derivatives) is
  what keeps the unconstrained `mlp` smooth along Vds; without it the `mlp` fails the
  benchmark smoothness check. The Hard-PCNN is smooth by construction (tanh, no clamp) and
  passed that check without the penalty in our synthetic runs, while the penalty cost it
  accuracy at low Vds and about 4x training time. Recommended Hard-PCNN run:

  ```bash
  python -m neuralcompact.pipeline finfet --model pcnn_hard --physics-weight smoothness=0
  ```

  Both are synthetic-data observations; re-check on BSIM-CMG data before quoting them.
- **Smooth derivatives.** A second-derivative penalty in Vgs and Vds keeps gm and gds smooth,
  which SPICE convergence needs.
- **Charge conservation.** Penalty on (Qg + Qd + Qs)². *Planned:* make it exact by predicting
  Qg and Qd and setting Qs = −(Qg + Qd).

## Benchmark (`template.py → benchmark`)

| Group | Metrics |
|---|---|
| Fit | Ids log-RMSE (decades), Ids relative RMSE, Q relative RMSE |
| Physics | zero-bias current, smoothness along Vgs and Vds, charge conservation |
| Figures of merit (reference vs model) | Vth,lin and Vth,sat (constant current, `i_crit`), SS (mV/dec), DIBL (mV/V), Ion, Ioff, Ion/Ioff |
| SPICE | Verilog-A → OpenVAF → ngspice inverter testbench: converged?, wall time, Newton iterations (`netlists/tb_inverter.cir`) |

## Baseline (synthetic, 300 epochs, CPU, ~13 s)

Ids 0.36 decades log-RMSE. Vth,lin 0.221 V vs 0.211 V reference. SS 79.8 vs 77.5 mV/dec.
DIBL 74 vs 63 mV/V. Charge-conservation and Vds-smoothness checks **fail** at this budget.
That shows the benchmark doing its job; they are the first things to improve.
