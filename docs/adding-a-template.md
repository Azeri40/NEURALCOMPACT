# Adding a device template

1. Copy `device_templates/_template/` to `device_templates/<name>/`.
2. Edit `template.yaml`:
   - `inputs` / `outputs`: what the network maps (terminal voltages and any state variables →
     currents, charges, state rates).
   - `data.sources`: at least `synthetic` (so tests run anywhere) plus real sources.
   - `model.output_transforms`: `asinh` for quantities spanning decades (currents),
     `linear` otherwise. `hard_zero_outputs` for exact I(0) = 0 when all-zero inputs mean
     zero bias.
   - `constraints`: any of `zero_current_at_zero_bias` (with `zero_inputs` for state
     variables), `smoothness`, `charge_conservation`, `odd_symmetry`. New ones go in
     `neuralcompact/physics/constraints.py` → `PENALTIES`.
   - `export`: port mapping and contributions for Verilog-A.
3. Implement `template.py`:
   - `load_data(source, **options) -> DeviceData`
   - `benchmark(predict, data) -> {"fit", "physics", "figures_of_merit", ...}`. Reuse
     `neuralcompact.benchmark.metrics` and `neuralcompact.physics.checks`; put new
     device-agnostic metrics in `metrics.py`.
4. Write a `README.md` covering data provenance, constraints, benchmark, and a baseline result.
5. Add a test that benchmarks the reference against itself (see `tests/test_templates.py`).
   A perfect predictor must score zero error and pass every physics check.
6. Run `python -m neuralcompact.pipeline <name>` and record the baseline in the README.

The registry picks the template up automatically. The API and agent see it with no code changes.
