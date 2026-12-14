# CompactAI · Team 17 execution plan

The first research milestone is an n-channel FinFET experiment that another team member can reproduce. Keep the existing Python package and [team responsibilities](../CONTRIBUTING.md). The schedule depends on access to reference data and simulation tools.

## 1. Establish the reference

- [ ] Samur and Tural select a permitted BSIM-CMG sweep or published dataset. Record provenance, units, model version, bias range and checksum.
- [ ] Verify that the source provides the drain current and terminal charges expected by [the FinFET template](../device_templates/finfet/template.yaml). Document missing quantities before choosing metrics.
- [ ] Polad reserves entire bias curves for testing before fitting any transforms. Keep validation separate for tuning. The existing random point split only supports a pilot.

## 2. Compare models

- [ ] Polad compares an unconstrained baseline with a constrained network using the same data, model capacity, seeds and training budget.
- [ ] Tural checks drain current at zero drain bias across gate voltages, derivative continuity and terminal charge balance. Report errors on held-out curves separately from the current full-data benchmark.
- [ ] Report I–V errors and extract threshold voltage, subthreshold swing, DIBL and Ion/Ioff where the sweep supports them. C–V evaluation needs reference capacitances or a documented charge differentiation method.

## 3. Verify the full workflow

- [ ] Samur compares exported Verilog-A predictions with Python on identical inputs. Record simulator versions, testbench, convergence failures and runtime. Mark missing tools as skipped.
- [ ] Ruslan verifies that answers cite the correct run and reject unsupported numbers. Əli displays the run status, data source, metrics and artifact links.
- [ ] A second teammate reruns the experiment from the recorded revision, configuration, seed and data identifier. Compare against agreed tolerances and log discrepancies.

## Follow-up

Validate RRAM with a documented switching protocol and device-specific metrics after the FinFET workflow is reproducible. Keep synthetic examples clearly labeled. Revisit distributed scheduling only if the measured workload requires it.
