# ADR-006 — Komanda repozitoriyasına (NEURALCOMPACT) inteqrasiya

**Status:** qəbul edildi (komanda review-u gözlənilir) · **Tarix:** 2026-12-15 · **Müəllif:** Əli Hüseynli

## Kontekst
Əlinin komponentləri əvvəlcə ayrıca lokal repoda, PDF-in run layout-una (meta.json, benchmark.json, …) uyğun
yazılmışdı. Komanda repozitoriyasında (`Azeri40/NEURALCOMPACT`, `main` = `0255c00`) artıq real modullar var:
`neuralcompact/runs.py` (run qeydi `runs/<id>/run.json`), `neuralcompact/pipeline.py`, `device_templates/`,
agent `backend/app/agent/orchestrator.py::run_agent(question, history)`, və Əliyə məxsus `backend/app/main.py`
skeleti (`/api/*`, `tests/test_api.py`).

## Qərarlar
1. **`backend/app/main.py`** (CONTRIBUTING.md-yə görə Əlinin faylı): `create_app()` factory-ə keçirildi; skeletin
   `/api/*` endpoint-ləri dəyişmədən `backend/app/routers/legacy_api.py`-yə köçürüldü. `tests/test_api.py` dəyişmədən keçir.
   `frontend/dist` varsa statik UI-nin verilməsi də saxlanıldı.
2. **İki run formatı:** `RunStore`, `MetricsService`, `RunService` əvvəlcə PDF artifact-larını, onlar yoxdursa `run.json`-u
   oxuyur (`metrics.fit`, `metrics.physics`, `metrics.figures_of_merit`, `metrics.spice`, `training.history`, `config`).
   Provenance açarı run.json daxilindəki dəqiq yeri göstərir (məs. `metrics.figures_of_merit.vth_lin_V`).
3. **Agent:** `AGENT_MODE=direct` default modulu `backend.app.agent.orchestrator`-dur; `ANTHROPIC_API_KEY` yoxdursa agent
   “unavailable” sayılır. Komandanın `ungrounded_numbers` siyahısı Əlinin grounding yoxlamasına əlavə olunur.
4. **Konfiqurasiya:** `NC_RUNS_DIR`, `NC_TEMPLATES_DIR` adları da qəbul olunur; default-lar repo kökündəki `runs/`, `device_templates/`.
5. **`pyproject.toml`:** `api` extra-ya `pydantic-settings`, `httpx`; yeni `ui` extra; `dev` extra `neuralcompact[ui]`,
   `pytest-cov`, `jsonschema`, `matplotlib` daxil edir ki, mövcud CI əmri (`pip install -e ".[api,train,dev]"`) dəyişmədən
   bütün testləri işlətsin. Ruff üçün yalnız router-lərdə `B008` (FastAPI `Depends`) istisnası.
6. **Toxunulmayan fayllar:** `render.yaml` (frontend üçün npm build gözləyir — Streamlit-ə uyğunlaşdırma və public deploy
   komanda qərarıdır), `.github/workflows/ci.yml`, `neuralcompact/`, `device_templates/`, `backend/app/agent/`, komandanın testləri.

## Nəticələr
- Komandanın real pipeline-ı ilə yaradılmış run-lar dashboard-da görünür (`tests/integration/test_team_pipeline.py`).
- `render.yaml`-dakı `neuralcompact-web` servisi hazırkı Streamlit UI ilə build olunmayacaq — PR-da açıq qeyd olunub.
- `POST /api/runs` API prosesində CPU training başladır (skeletin davranışı); GPU serverdə training Slurm Gateway ilə olmalıdır.
