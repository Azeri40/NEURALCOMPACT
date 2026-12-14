# Contributing

- Branch from `main`, open a pull request, and keep CI (`pytest`) green.
- **Templates**: follow `docs/adding-a-template.md`. Every template needs a synthetic source
  and a self-benchmark test.
- **Frontend**: lives in `frontend/`; API contract in `frontend/README.md`.
- **Never commit secrets** (`.env` is git-ignored) or large raw data (`data/raw/` is
  git-ignored; commit a fetch script instead).
- **Numbers in docs or answers must come from a logged run.** Put the run id next to any
  result you quote.

## Team responsibilities

| Lead | Area | Starting points |
| --- | --- | --- |
| Tural Usubov | Project coordination, device definitions and physics checks | `device_templates/`, `neuralcompact/physics/` |
| Əli Hüseynli | Frontend and API integration | `frontend/`, `backend/app/main.py` |
| Polad İbrahimli | Model training and evaluation | `neuralcompact/training/`, `neuralcompact/benchmark/` |
| Samur Eyyubov | Data generation, simulation and Verilog-A | `neuralcompact/data/`, `neuralcompact/spice/`, `neuralcompact/export/` |
| Ruslan Sadıqov | Agent tools, run tracking and CI | `backend/app/agent/`, `neuralcompact/runs.py`, `.github/workflows/` |

For research changes, describe the data source, split, seed and baseline in the pull request. Record skipped checks and explain what is needed to run them.
