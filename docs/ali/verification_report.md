# Verification report — Əli Hüseynli

## 0. Komanda repozitoriyasında yoxlama (NEURALCOMPACT, branch `feature/ali-backend-ui`, 2026-12-15)

| Əmr / yoxlama | Nəticə |
|---|---|
| `python -m pytest --cov` | **313 passed** (komandanın `tests/test_api.py`, `test_pipeline.py`, `test_templates.py`, `test_metrics.py` daxil) |
| `tests/integration/test_team_pipeline.py` | 10 passed: `neuralcompact.pipeline` ilə yaradılmış FinFET/RRAM run-ları API-dən oxunur; hər göstərilən dəyər `run.json`-dakı yerinə bərabərdir; real `orchestrator.run_agent` loop-u (yalnız LLM client skriptləşdirilib) → grounded cavab; saxta rəqəm → unverified |
| Ruff (komanda konfiqurasiyası, Əlinin faylları) | All checks passed |
| `generate_openapi.py --check` | up to date |
| `run_local.py` + `smoke_test.py` (2 team run) | PASSED |
| `perf_test.py` (200 sorğu, 4 paralel) | p95: /health 50.7, /runs 133.0, /runs/{id} 270.0, /metrics 293.1 ms — hədəf ödənilir, lakin ehtiyat azdır |
| Screenshot-lar | `docs/ali/evidence/screenshots/team_repo/` (synthetic data mənbəli smoke run-lar — elmi nəticə deyil) |

İnteqrasiya zamanı tapılıb düzəldilən xətalar: komanda run ID-ləri (`YYYYMMDD-HHMMSS-xxxxxx`) grounding-də rəqəm sayılırdı;
FoM açarları (`vth_lin_V`) böyük/kiçik hərfə görə tapılmırdı və provenance açarı `fom.` kimi səhv yazılırdı; status/config mənbəyi
`meta.json`/`config.yaml` kimi göstərilirdi (əslində `run.json`); replay hadisələrinin mənbə adları.

Coverage (komanda repo): backend/app 93.0%, frontend 81.8%, scripts 48.3%, ümumi 83.0%.

---

## Əvvəlki lokal repozitoriyada yoxlama

**Tarix:** 2026-12-15 · **Mühit:** Windows 11 Pro, 16 CPU, Python 3.13.9, `.venv` (`requirements-ali.txt`), GPU istifadə olunmayıb.
Avtomatik yaradılmış sübut: `docs/ali/evidence/ali_report_20261214T234151Z.md` (`python scripts/generate_ali_report.py`).

## 1. İcra olunan əmrlər və nəticələr

| Əmr | Nəticə |
|-----|--------|
| `python -m pytest --cov` | **285 passed**, 0 failed, 0 skipped |
| `python -m ruff check backend/app frontend scripts tests` | All checks passed |
| `python scripts/generate_openapi.py --check` | OpenAPI documents are up to date (26 path) |
| `python scripts/run_local.py --dev` | backend sağlam, Streamlit açıldı (127.0.0.1) |
| `python scripts/smoke_test.py --base-url http://127.0.0.1:8010` | 20/20 PASS (traversal probları 404) |
| `python scripts/perf_test.py … --requests 200 --concurrency 4` | p95 ≤ 107 ms, səhv 0% |
| Headless Edge screenshot-ları (8 səhifə) | `docs/ali/evidence/screenshots/` |

## 2. Testlər (fayl üzrə)

| Qrup | Fayllar | Nə yoxlanılır |
|------|---------|---------------|
| Backend unit | `tests/backend/test_storage.py`, `test_storage_edges.py`, `test_report_shapes.py`, `test_run_service_edges.py` | RunStore, JSON/JSONL/CSV/YAML, limitlər, report formaları, loss progress, sort |
| API contract | `tests/backend/test_api_contract.py` | hər endpoint canlı OpenAPI-yə qarşı jsonschema; commit olunmuş OpenAPI aktualdır |
| Security | `tests/security/test_security.py` | traversal (encoded, Windows, UNC, NUL, symlink), auth, CORS, oversize, redaksiya, icazəsiz ləğv |
| Agent | `tests/integration/test_agent_integration.py` | direct/http/file/dev/disabled, timeout, crash, malformed, grounding |
| Jobs/Gateway | `tests/integration/test_jobs.py`, `test_direct_gateway.py` | statuslar, səbəblər, read-only ledger, ləğv icazəsi, büdcə |
| E2E | `tests/integration/test_end_to_end.py` | sual → file bridge → run → artifact → dashboard; offline replay |
| Frontend | `tests/frontend/test_ui_pages.py` (AppTest), `test_charts.py`, `test_no_hardcoded_metrics.py` | bütün səhifələr, xəta/boş hallar, log oxu, hardcoded rəqəm yoxlaması |
| Backup | `tests/backup/test_backup.py` | saxta Jupyter server: verify, incremental, mismatch, resume, timeout, unsafe adlar, dry-run, 3 təsadüfi fayl |

Test double-lar (saxta agent, saxta `slurm.gateway`, saxta Jupyter server) açıq etiketlidir; onlar real modulların yoxlanması sayılmır.

## 3. Coverage (ölçülmüş)

| Hissə | Coverage |
|-------|----------|
| `backend/app` | **93.3%** (hədəf ≥ 90%) |
| backend məntiqi (services + storage + security + adapters) | 91.3% (əvvəlki ölçüm) |
| `security.py` / `storage.py` | 94% / 94% |
| `frontend` | 81.8% |
| `scripts` | 48.3% (launcher/perf/smoke/report skriptləri əl ilə icra olunub, unit test edilməyib) |
| Ümumi | 82.8% |

## 4. Performans (`docs/ali/evidence/perf_dev_fixtures.json`)

200 sorğu/endpoint, 4 paralel, 10 warm-up, 5 fixture run, lokal 127.0.0.1:

| Endpoint | p50 | p95 | max | səhv |
|----------|-----|-----|-----|------|
| `/health` | 15.6 ms | 28.0 ms | 42.9 ms | 0% |
| `/runs` | 66.5 ms | 89.0 ms | 101.2 ms | 0% |
| `/runs/{id}` | 85.3 ms | 107.0 ms | 120.8 ms | 0% |
| `/runs/{id}/metrics` | 61.1 ms | 83.0 ms | 108.4 ms | 0% |

PDF hədəfi (p95 < 300 ms) **bu şəraitdə** ödənilir. Real run sayı və server (JupyterLab, 1 CPU) üzərində təkrar ölçülməlidir.

## 5. Təhlükəsizlik nəticələri

Qorunma tətbiq olunub və test olunub: path traversal (13 hücum nümunəsi), symlink escape, absolut/Windows yolları, run ID injection,
checkpoint serve edilməməsi (403), unsafe YAML (`safe_load`), pickle yüklənməməsi, request ölçü limiti (413), malformed JSON (422),
secret redaksiyası (agent trace, log, config, backup log), xəta mesajlarında yol sızmaması, `API_TOKEN` + `hmac.compare_digest`,
qeyri-lokal host üçün token məcburiyyəti, CORS `*` qadağası, icazəsiz ləğvin rəddi, Slurm əmrlərinin API-dən çağırılmaması,
SQL identifikatorlarının validasiyası, backup URL-ində token qadağası.

## 6. İş zamanı tapılıb həll edilən xətalar

| Xəta | Həll |
|------|------|
| Grounding: saxta “99.7” vahid çevirməsi ilə təsadüfən “grounded” olurdu | çevrilmiş uyğunluq üçün 0.05% tolerans |
| Redaksiya: sətir əvvəlindəki `token=…` maskalanmırdı | ümumi case-insensitive nümunə |
| `frontend/pages/` Streamlit-in köhnə multipage aşkarlaması ilə toqquşurdu | `frontend/views/`-ə köçürüldü |
| `/?replay=` əvəzinə `/replay` “Page not found” verirdi (default səhifə `/`-dədir) | Home default qaldı; `?replay=` → `st.switch_page` |
| I–V qrafikində model markerləri reference xəttini örtürdü | marker seyrəltmə, reference üstdə çəkilir |
| Qrafik mənbə qeydi x oxu başlığı ilə üst-üstə düşürdü; log oxda sıx tick-lər | alt margin, yalnız dekada tick-ləri |
| `benchmark.json`-da `accuracy` bloku tanınmırdı | `metrics` və ya `accuracy` qəbul olunur |
| `.gitignore`-dakı `backup/` `tests/backup/`-u gizlədirdi | nümunələr repo kökünə bağlandı |
| Backup resume: buferlənmiş oxuma kəsilmədə qismən datanı itirirdi | buffersiz `iter_bytes()` |

## 7. Qalan məhdudiyyətlər (real sübut yoxdur)

- Ruslan-ın real `run_agent`, agent worker, `slurm.gateway`, `jobs.db`, `ExperimentConfig` ilə inteqrasiya — yoxlanılmayıb.
- Polad/Tural/Samur-un real artifact-ları ilə dashboard — yoxlanılmayıb (bütün UI sübutları fixture-lərlədir).
- F-07 JupyterLab proxy, real server backup-u, 5 ardıcıl gün backup, real run ilə 3 ardıcıl demo, real run ilə replay — **pending**.
- Performans server mühitində ölçülməyib.

## 8. Sübutların yeri

`docs/ali/evidence/` — `coverage.json`, `perf_dev_fixtures.json`, `ali_report_*.md`, `screenshots/*.png`.
