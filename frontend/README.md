# Frontend — CompactAI results dashboard (Streamlit, Python)

Owner: Əli Hüseynli. The UI is a Streamlit app written only in Python (no Node.js build,
no hand-written HTML/CSS/JS; see `docs/decisions/ADR-001-python-only-ui-and-backend.md`).

```bash
python -m pip install -r requirements-ali.txt      # or: pip install -e ".[api,ui]"
python scripts/run_local.py                        # backend :8000 + UI :8501 (real runs/)
python scripts/run_local.py --dev                  # labelled DEVELOPMENT / TEST FIXTURE data
# separately:
python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
python -m streamlit run frontend/app.py            # reads API_BASE_URL (default http://127.0.0.1:8000)
```

Replay of a completed run: `http://127.0.0.1:8501/?replay=<run_id>`.

## Layout

| Path | Content |
|---|---|
| `app.py`, `navigation.py` | entry point, page registry (`st.navigation`) |
| `api_client.py` | the only way the UI gets data (HTTP to the backend) |
| `views/` | pages: Home, AI Workspace, Experiments, Results Dashboard, Benchmarks, Physics, Exports & SPICE, Device Library, Training Jobs, Replay, Settings |
| `charts/` | Plotly figures (loss, I–V lin/log, residuals, physics, comparison, SPICE) |
| `components/` | provenance captions, metric cards, tool trace, error panels |

The UI never reads files itself and contains no hardcoded scientific numbers
(`tests/frontend/test_no_hardcoded_metrics.py`). Every value shows its source:
`<run_id>/<artifact> · key · sha256`.

## API the UI talks to

Interactive docs: run the backend and open `http://127.0.0.1:8000/docs`; contract in
`docs/api/openapi.yaml`.

| Method | Path | Use |
|---|---|---|
| GET | `/health`, `/ready`, `/capabilities` | component status |
| GET | `/runs`, `/runs/{id}` | run list (filter/sort/paginate) and detail |
| GET | `/runs/{id}/config`, `/loss`, `/metrics`, `/benchmark`, `/physics`, `/simulation` | values with provenance |
| GET | `/runs/{id}/artifacts[/{path}]`, `/runs/{id}/table/{path}` | safe artifact listing/download, CSV tables |
| GET | `/runs/{id}/replay` | recorded events of a completed run |
| POST | `/runs/compare` | side-by-side comparison with fairness warnings |
| POST | `/chat`, GET `/chat/{id}` | agent question → answer, tool trace, run links, grounding |
| GET | `/templates`, `/templates/{id}` | device templates from `device_templates/` |
| GET | `/jobs`, `/jobs/{id}`, `/jobs/budget`; POST `/runs/{id}/cancel` | Job Gateway (read-only ledger) |

Runs written by `neuralcompact/pipeline.py` (`runs/<id>/run.json`, `model.va`) and runs in
the PDF layout (`meta.json`, `benchmark.json`, `physics_report.json`, …) are both read.

### Team skeleton endpoints (unchanged)

`/api/health`, `/api/templates[/{name}]`, `POST /api/agent/chat`, `POST /api/runs`,
`/api/runs[/{id}]`, `/api/runs/{id}/verilog-a` keep their original behaviour
(`backend/app/routers/legacy_api.py`, tested by `tests/test_api.py`).
