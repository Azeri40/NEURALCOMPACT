# CompactAI

Physics-constrained neural compact modeling platform (Team 17).

| Layer | Technology | Where |
|---|---|---|
| Frontend | React 19 + TypeScript + Vite + Tailwind 4 | `src/` → Vercel (`api/proxy.ts`, `vercel.json`) |
| API gateway | Spring Boot 3.5 / Spring Cloud Gateway (WebFlux), Java 21 | `backend/gateway` :8080 |
| Research API | Spring Boot (Web, Validation, Security, Actuator, springdoc) | `backend/research-service` 127.0.0.1:8083 |
| Accounts / scores | Spring Boot + SQLite | `backend/user-service` :8081, `backend/score-service` :8082 |
| Scientific bridge | Python FastAPI (agent, job gateway, config validation) | `backend/python_bridge` 127.0.0.1:8001 |
| Science, ML, SPICE | Python (teammates' modules) | `agent/`, `slurm/`, device templates |
| Fizi AI | Ollama (local, free) or an OpenAI-compatible endpoint; keys stay server-side | research-service `fizi/` |

The former Python API (`backend/app`, FastAPI) is kept for reference and parity testing:
`python scripts/compare_backends.py` compares both APIs request by request (86/86 identical).

## Start

```powershell
.\CompactAI.cmd start            # all services + web app, opens http://127.0.0.1:3000
.\CompactAI.cmd start -Tunnel    # also opens a Cloudflare Quick Tunnel to the gateway
.\CompactAI.cmd start -Tunnel -Deploy   # ...and points the Vercel site at the new tunnel URL
.\CompactAI.cmd status
.\CompactAI.cmd stop             # stops only what the launcher started
```

After a reboot, run `CompactAI.cmd start -Tunnel -Deploy` again: a Quick Tunnel gets a new
URL each time, and `-Deploy` updates `BACKEND_URL` on Vercel and redeploys.
`-Build` rebuilds the Java jars first (needs Maven). Without `COMPACTAI_TEAM_DIR` the
launcher serves labelled development fixtures from `.compactai_dev`.

Secrets (`jwt_secret`, `proxy_key`, `bridge_token`) are generated once into
`%USERPROFILE%\CompactAI\secrets.json` (readable only by the current user). Nothing secret is
in the repository or the frontend bundle.

## Public access

```
browser → https://<project>.vercel.app  (static site + /api/* serverless proxy)
        → Cloudflare Tunnel (HTTPS) → gateway :8080 on the lab computer
        → research-service :8083 → Python bridge :8001 / run artifacts / Ollama
```

- The Vercel function adds `X-CompactAI-Proxy-Key`; the gateway rejects tunnel requests without it.
  Only `/api/health` is public. Nothing outside `/api/**` is reachable through the tunnel.
- GPU job submission and cancellation are refused for remote callers (Vercel, gateway and research-service).
- Per-client rate limits: 240 requests/min, 20 auth/min, 8 Fizi messages/min.
- Internal services listen on 127.0.0.1 only. No firewall rule or Windows service is installed.
- A named tunnel with a stable hostname needs a domain on a Cloudflare account; a Quick Tunnel needs none.

## Tests

```powershell
cd backend; mvn test          # 59 JUnit tests (path security, redaction, Fizi store/streaming split, API contract, edge security)
npm test                      # Vitest: SSE parser, formatting, Markdown/KaTeX rendering
.venv\Scripts\python -m pytest -q   # 285 Python tests
```

## Frontend

```
src/
├── api/          fetch client
├── fizi/         Fizi AI: store, SSE client, chat UI, mascot (FiziAvatar, FiziMascot), fizi.css (scoped styles)
├── components/   Header/footer layout, command palette, charts
├── game/         Gate Keeper physics game
├── three/        lazy-loaded three.js device scenes
└── pages/        Home, Workspace, FiziPage, Devices, Experiments, Benchmarks, Lab, Exports, Team, Join
```

The original white UI (commit 7fa2c62) is unchanged; Fizi adds one nav item, the `/fizi` page and the
floating mascot. Fizi styles live only in `src/fizi/fizi.css` and are scoped to `fizi-*` / `prose-fizi`.

Every scientific value comes from run artifacts and carries its source file. Development
fixtures and replays are labelled as such.

---

# CompactAI platforması — Python (Əli Hüseynli: UI Integration & Backend Lead)

> Yuxarıdakı React/Java hissəsi əvvəlki UI-dir və dəyişdirilməyib (ADR-001). PDF-in tələb etdiyi platforma —
> Streamlit UI + FastAPI backend + Results Storage + backup — aşağıdakı **yalnız Python** komponentlərdir.

## Əlinin məsuliyyətləri (PDF §8.2)
UI auditi, FastAPI backend və OpenAPI contract, read-only Results Storage, eksperiment dashboard-u, agent və Job Gateway
inteqrasiyası, job status polling, replay mode, off-server backup, backend/UI testləri, canlı demo.

## Arxitektura
```
Streamlit (frontend/) ──HTTP──► FastAPI (backend/app/) ──► RunStore ──► runs/<run_id>/   (read-only)
                                                      ├──► JobsDbReader ─► slurm/jobs.db (read-only)
                                                      ├──► Agent adapter (direct | http | file | dev | disabled)
                                                      └──► Gateway adapter (slurm.gateway; cancel/submit/budget)
```
| Qovluq | Məzmun |
|--------|--------|
| `backend/app/` | `main.py` (`create_app`), `settings.py`, `storage.py`, `security.py`, `routers/`, `services/`, `adapters/` |
| `frontend/` | `app.py`, `navigation.py`, `api_client.py`, `views/` (səhifələr), `components/`, `charts/` |
| `scripts/` | `run_local.py`, `check_environment.py`, `generate_openapi.py`, `smoke_test.py`, `perf_test.py`, `pull_backup.py`, `verify_backup.py`, `make_backup_manifest.py`, `generate_ali_report.py` |
| `tests/` | backend, frontend (AppTest), integration, security, backup, fixtures |
| `docs/` | `api/openapi.{yaml,json}`, `ali/*`, `decisions/ADR-*`, `ui_audit.md`, `ui_test_checklist.md` |

## Quraşdırma (Windows / Linux, GPU lazım deyil)
```bash
python -m venv .venv
.venv\Scripts\activate                 # Linux/macOS: source .venv/bin/activate
python -m pip install -r requirements-ali.txt
copy .env.example .env                 # Linux: cp .env.example .env   — COMPACTAI_TEAM_DIR-i düzəlt
python scripts/check_environment.py
```

## Başlatma
```bash
python scripts/run_local.py            # live/local: TEAM_DIR/runs-dan real nəticələr
python scripts/run_local.py --dev      # DEVELOPMENT / TEST FIXTURE data (.compactai_dev/, hər yerdə etiketli)
```
Ayrıca: `python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000` və `python -m streamlit run frontend/app.py`.
UI: http://127.0.0.1:8501 · API docs: http://127.0.0.1:8000/docs · Replay: http://127.0.0.1:8501/?replay=<run_id>

## Rejimlər
- **Development:** `COMPACTAI_MODE=development`, `AGENT_MODE=dev` — fixture-lər və “[DEVELOPMENT ADAPTER]” cavabları, açıq etiketli.
- **Live:** `COMPACTAI_MODE=live`, `AGENT_MODE=direct|http|file`, `GATEWAY_MODE=direct`. Agent yoxdursa: “Agent unavailable — live integration is not currently connected.” (saxta cavab yoxdur).
- **Replay:** tamamlanmış run-ın qeyd olunmuş hadisələri; LLM, GPU və internet tələb etmir.

## API
Endpoint-lər: `/health`, `/ready`, `/capabilities`, `POST /chat`, `GET /chat/{id}`, `/runs` (+ `/{id}`, `/config`, `/loss`,
`/metrics`, `/physics`, `/benchmark`, `/simulation`, `/artifacts[/{path}]`, `/table/{path}`, `/replay`), `POST /runs/compare`,
`POST /runs/{id}/cancel`, `/templates[/{id}]`, `/jobs[/{id}]`, `/jobs/budget`, `POST /experiments/validate|submit`.
Contract: `docs/api/openapi.yaml` — `python scripts/generate_openapi.py` (yenilə) / `--check` (yoxla).

## Testlər
```bash
python -m pytest                           # bütün testlər
python -m pytest --cov                     # coverage
python -m ruff check backend/app frontend scripts tests
python scripts/smoke_test.py --base-url http://127.0.0.1:8000
python scripts/perf_test.py --base-url http://127.0.0.1:8000 --out docs/ali/evidence/perf.json
python scripts/generate_ali_report.py      # hamısını işlədib docs/ali/evidence/ali_report_<tarix>.md yazır
```

## Backup
Serverdə: `python scripts/make_backup_manifest.py --team-dir $COMPACTAI_TEAM_DIR`; laptopda:
`python scripts/pull_backup.py --dest D:/CompactAI-backup` və `python scripts/verify_backup.py --dest D:/CompactAI-backup --sample 3 --remote`.
Gündəlik cədvəl: `docs/ali/deployment.md` §5. Token yalnız `COMPACTAI_JUPYTER_TOKEN` mühit dəyişənində.

## Deployment və inteqrasiya
- Lokal / JupyterLab / file bridge, F-07 proxy testi: `docs/ali/deployment.md`.
- Komanda üzvləri üçün data formatları və nümunələr: `docs/ali/integration_contracts.md`.
- Status və sübutlar: `docs/ali/implementation_status.md`, `docs/ali/verification_report.md`, `docs/ali/requirements_traceability.md`.

## Problemlərin həlli
| Simptom | Səbəb / həll |
|---------|--------------|
| UI: “Backend unreachable” | Backend işləmir — `python scripts/run_local.py` və ya `API_BASE_URL`-i yoxla |
| Run siyahısı boşdur | `COMPACTAI_TEAM_DIR/runs` yoxdur — `check_environment.py` |
| Jobs: “gateway_unavailable” | `jobs.db` tapılmadı (`JOBS_DB_PATH`) — tamamlanmış nəticələr yenə görünür |
| Backend başlamır: API_TOKEN | `API_HOST` 127.0.0.1 deyil — token təyin et və ya lokal host işlət |
| Port məşğuldur | `run_local.py --api-port 8010 --ui-port 8511` |
