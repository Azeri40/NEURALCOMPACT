# NeuralCompact

**Team 17 · CompactAI · Applied research**

Can a neural model reproduce a transistor’s current and charge curves while respecting device physics? NeuralCompact pairs device templates with training, evaluation and Verilog-A export. The agent is designed to answer questions using recorded experiments.

**Current scope** — FinFET and RRAM templates default to synthetic data. These runs exercise the software. Reference-device accuracy, C–V agreement, simulator convergence and live agent behavior still need verification. The frontend currently contains an API contract.

[One-page plan (AZ)](output/pdf/CompactAI-Team17.pdf) · [Milestones](docs/plan.md) · [Team roles](CONTRIBUTING.md) · [Architecture](docs/architecture.md)

**CompactAI full-stack app** (React site, Spring Boot API, Python bridge, Fizi AI, Vercel + Cloudflare Tunnel): [docs/ali/compactai-fullstack.md](docs/ali/compactai-fullstack.md)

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
