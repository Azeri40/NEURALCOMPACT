# NeuralCompact

**Team package** — See [START_HERE.md](START_HERE.md) for the automatic launchers.

**Team 17 · CompactAI · Applied research**

Can a neural model reproduce a transistor’s current and charge curves while respecting device physics? NeuralCompact pairs device templates with training, evaluation and Verilog-A export. The agent is designed to answer questions using recorded experiments.

**Current scope** — FinFET and RRAM templates default to synthetic data. These runs exercise the software. Reference-device accuracy, C–V agreement, simulator convergence and live agent behavior still need verification. The local notebook lab below is separate from the synthetic pipeline and Streamlit dashboard.

[One-page plan (AZ)](output/pdf/CompactAI-Team17.pdf) · [Milestones](docs/plan.md) · [Team roles](CONTRIBUTING.md) · [Architecture](docs/architecture.md)

## Local notebook lab

Start with `./scripts/run_notebook_lab.sh` and open [Device Library](http://127.0.0.1:3000/devices).
Use `--build` after editing the React site. The launcher uses the project virtual environment.
On a fresh checkout, install Node with npm, Python 3.11+ and Ollama, then run

```bash
python3 -m venv .venv
.venv/bin/python -m pip install torch --index-url https://download.pytorch.org/whl/cpu
.venv/bin/python -m pip install -e '.[lab]'
ollama pull gemma4:12b
./scripts/run_notebook_lab.sh --build
```

The first launch trains the seven project baselines. Run `.venv/bin/python -m backend.lab.jobs`
to regenerate them. Keep Ollama running on 127.0.0.1:11434 for chat. Browsing runs works offline.
This single-user React and FastAPI setup uses the Fizi interface from the full-stack branch.
It does not run the Java accounts or leaderboard services.

1. Open a template and download the example CSV. Keep the header, units, sweep order, base device and transfer groups. The notebooks contain fixed operating points and plots, so incomplete sweeps may fail.
2. Select **Retrain with Fizi**, attach UTF-8 CSV or TXT (comma, semicolon, tab or whitespace separated, up to 12 MB total) and send. MTJ accepts two inputs and uses the project companion when only one is supplied. FeRAM uses the frequency sweep. GaN reconstructs the three NPZ captures from I/Q rows using the project sample rates.
3. Follow the run in **Experiments**. The worker executes copies of the registered Python notebook cells on CPU, one uploaded run at a time, with a one-hour limit. Closing chat leaves submitted training running. Test metrics use each notebook’s own evaluation split. Transfer tables, plots, weights, executed notebooks, input hashes and Verilog-A stay in `runs/notebooks/<id>/`. The UI exposes the reports and sources. Verify simulator compatibility and physical constraints separately.
4. Only run locally on a trusted computer. Anyone with access to the local service can view benchmark artifacts. Chat history is stored by browser ID under `runs/fizi/`. Removing a conversation retains training files. Gemma receives the question and tool context. The uploaded data rows go to the notebook worker. Only trusted, repository-controlled notebooks should be registered.

The FinFET pipeline is separate and has no root-level notebook on this branch.

### Verify notebook exports

With OpenVAF and OSDI-enabled ngspice on PATH, the local lab checks new completed runs automatically. Tested with OpenVAF-Reloaded 0.4-153-g2e066436 and ngspice 45.2. To repeat both sets of checks from the repository root, run

```bash
.venv/bin/python -m neuralcompact.spice.notebooks
.venv/bin/python -m neuralcompact.spice.notebooks --originals
```

The first command checks website runs. Append a run ID to select a single experiment. The second checks existing root notebook outputs. Both leave raw sources intact. Find checked sources, logs, decks and reports under `runs/spice-checks/<run>/<module>/`. In [Experiments](http://localhost:3000/experiments), select a variant and download the source and test decks together. Choose **Simulate in Lab** to open that variant in the [local simulator](http://localhost:3000/lab?view=simulator). **Run simulation** recompiles the model, runs the registered decks and checks parity. Use the trace buttons to inspect the simulated waveforms. One manual simulation can run at a time. Extract each ZIP separately and run `sh run.sh` there to regenerate simulator traces. The Python commands above also recompute parity using the local checkpoints.

The limit is 1e-6 for the maximum absolute difference divided by peak absolute reference per signal. References use float64 evaluation of the trained networks with frozen export constants. Transistors use DC sweeps and a loaded pulse convergence check. CMOS and GAA also have AC capacitance checks. MTJ uses deterministic resistance trajectories at two currents. ReRAM, FeRAM and GaN TCN require the sampled control deck to update state after each operating point. Standalone transient simulation of those three is unsupported. These checks establish agreement in the tested cases. Validate new circuits and bias ranges separately.

## Run locally

From the repository root with Python 3.11 or newer, run the core tests.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[dev]'
python -m pytest -q -rs
```

For the training and API tests, install the optional dependencies. Then run a short synthetic experiment.

```bash
python -m pip install -e '.[api,train,dev]' --extra-index-url https://download.pytorch.org/whl/cpu
python -m pytest -q
python -m neuralcompact.pipeline finfet --source synthetic --epochs 3
```

Check the status and metrics in `runs/<id>/run.json`. Successful FinFET runs also write `model.json` and `model.va`. Keep generated files local.

Start the API with `uvicorn backend.app.main:app --reload` and open [the API docs](http://localhost:8000/docs). Set `ANTHROPIC_API_KEY` in the environment for agent chat. See [.env.example](.env.example) for configuration.

## Find the code

| Area | Location |
| --- | --- |
| Device specifications, data and netlists | [Device templates](device_templates/) · [Add a template](docs/adding-a-template.md) |
| Experiment execution | [Pipeline](neuralcompact/pipeline.py) · [Training](neuralcompact/training/) · [Run records](neuralcompact/runs.py) |
| Device validation | [Physics](neuralcompact/physics/) · [Benchmarks](neuralcompact/benchmark/) |
| Circuit integration | [Verilog-A](neuralcompact/export/) · [SPICE](neuralcompact/spice/) |
| User interaction | [API](backend/app/main.py) · [Agent tools](backend/app/agent/) · [Frontend contract](frontend/README.md) |
| Verification | [Tests](tests/) · [GitHub Actions](.github/workflows/ci.yml) |

## Results dashboard and API (Əli Hüseynli)

A Streamlit results dashboard (`frontend/`, Python only) and a FastAPI backend with read-only
Results Storage, provenance on every value, agent/Job-Gateway adapters, replay and off-server backup.
It reads the run records written by `neuralcompact/pipeline.py` (`runs/<id>/run.json`, `model.va`)
and calls the team agent (`backend/app/agent/orchestrator.run_agent`). The `/api/*` endpoints above
are unchanged.

```bash
python -m pip install -e '.[api,ui,dev]'          # tested versions: requirements-ali.txt
python scripts/run_local.py                       # API http://127.0.0.1:8000/docs, UI http://127.0.0.1:8501
python scripts/run_local.py --dev                 # labelled DEVELOPMENT / TEST FIXTURE data only
```

Documentation (Azerbaijani, technical terms in English): [frontend/README.md](frontend/README.md),
[docs/ali/](docs/ali/) (status, integration contracts, deployment, verification, defense guide),
[docs/api/openapi.yaml](docs/api/openapi.yaml), [docs/decisions/](docs/decisions/).
