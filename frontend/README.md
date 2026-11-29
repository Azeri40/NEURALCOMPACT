# Frontend

Ali's UI goes in this folder (any framework). The backend doesn't care which one, as long as:

1. **It builds to `frontend/dist/`** with `npm run build` (Vite default). If yours outputs
   elsewhere, change `staticPublishPath` in `render.yaml`.
2. **It reads the API base URL from an env var** at build time, e.g. `VITE_API_URL`
   (set in `render.yaml`). Locally: `VITE_API_URL=http://localhost:8000`.

If `frontend/dist/` exists, the backend also serves it itself, so one service can host both.

## API the UI talks to

Interactive docs: run the backend and open `http://localhost:8000/docs`.

| Method | Path | Use |
|---|---|---|
| GET | `/api/health` | status, whether training and the agent are available |
| GET | `/api/templates` | template cards (name, device type, inputs/outputs, constraints, benchmarks) |
| GET | `/api/templates/{name}` | full spec + README markdown for a template page |
| POST | `/api/agent/chat` | `{message, history}` → `{answer, run_ids, trace, ungrounded_numbers}` |
| POST | `/api/runs` | start a run directly `{template, model?, training?}` → `{id}` |
| GET | `/api/runs?template=` | run list |
| GET | `/api/runs/{id}` | run record: config, status, metrics (fit / physics / figures_of_merit) |
| GET | `/api/runs/{id}/verilog-a` | exported Verilog-A model (text) |

UI notes:
- Every run id in an agent answer should link to its run page.
- If `ungrounded_numbers` is non-empty, show a warning: those numbers were not found in any
  tool result.
- RRAM run metrics include `metrics.loop` (`v`, `i_reference`, `i_model`) for plotting the I-V loop.
- Poll `GET /api/runs/{id}` until `status` is `completed` or `failed`.
