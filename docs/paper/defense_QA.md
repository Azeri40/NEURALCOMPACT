# NeuralCompact paper: defense Q&A

Companion to paper/main.pdf. Copied from the appendices of CompactAI_Team17_Final_Report.md.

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
