# RRAM template

Bipolar resistive RAM with one internal state **w ∈ [0, 1]** (0 = HRS, 1 = LRS).
One network learns two outputs from **(V, w)**:

- **I(V, w)**: the conduction current
- **dw/dt(V, w)**: the switching dynamics

## I-V curve prediction (the benchmark)

`template.py` integrates the *learned* dw/dt along a triangular voltage sweep
(0 → +1.2 V → −1.2 V → 0, two cycles) and computes the predicted current. The same
integrator runs on the reference device, and the two hysteresis loops are compared:

| Group | Metrics |
|---|---|
| Fit | loop current log-RMSE (decades), state RMSE along the loop, grid I log-RMSE, grid dw/dt relative RMSE |
| Physics | I(0, w) = 0 for all w, odd symmetry I(−V) = −I(V) at fixed w, smoothness in V |
| Figures of merit | V_set, V_reset, on/off ratio at V_read = 0.2 V, hysteresis loop area |

`metrics.loop` holds the downsampled `v`, `i_reference`, `i_model` arrays for plotting.

## Data sources

| Source | Status | Notes |
|---|---|---|
| `synthetic` | working | Smooth threshold-switching model with sinh conduction. Not calibrated. |
| `dataset` | needs work | Measured RRAM data has no observable w. Estimate the state first (e.g. from read-current maps after programming pulses) and save `v,w,i,dwdt`. The benchmark also needs the measured loop; see the TODO in `_reference_loop`. |

## Export

The Verilog-A export puts w on an internal node `wstate` (unit capacitor integrating
dw/dt). **TODO:** bound w to [0, 1] in the exported model. The Python integrator clips it;
the Verilog-A does not yet.

## Baseline (synthetic, CPU)

| epochs | time | loop log-RMSE | V_set (ref 0.708) | V_reset (ref −0.603) | on/off (ref 102) |
|---|---|---|---|---|---|
| 300 | 20 s | 1.14 dec | 0.748 | −0.568 | 4.3 |
| 1500 (default) | 70 s | 0.47 dec | 0.718 | −0.588 | 39.5 |

The on/off ratio is the hardest figure because the HRS branch is small. Weighting
low-current points or training I and dw/dt as separate heads are good next steps.
