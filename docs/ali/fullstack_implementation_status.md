# Əli Hüseynli — Implementation Status (progress tracker)

Yeganə izləmə mənbəyi; işi davam etdirmək üçün buradan başla. Son yeniləmə: 2026-12-16.

## Faktiki nəticələr (2026-12-15)
- `python -m pytest` → **285 passed**, 0 skipped.
- Coverage: backend/app **93.3%**, frontend 81.8%, ümumi 82.8% (`docs/ali/evidence/coverage.json`).
- `ruff check backend/app frontend scripts tests` → All checks passed.
- Smoke test (`scripts/smoke_test.py`) 20/20 PASS; perf p95 ≤ 107 ms (fixture data, `docs/ali/evidence/perf_dev_fixtures.json`).
- `scripts/generate_openapi.py --check` → up to date.

| # | Mərhələ | Status |
|---|---------|--------|
| 0 | UI auditi (`docs/ui_audit.md`) | DONE |
| 1 | Backend (settings, schemas, storage, security, services, adapters, routers) | DONE |
| 2 | Backend testləri | DONE |
| 3 | Streamlit frontend (`frontend/views`, `components`, `charts`) | DONE (ekran görüntüləri ilə yoxlanıldı) |
| 4 | Backup (`pull_backup.py`, `verify_backup.py`, `make_backup_manifest.py`) | DONE (saxta server ilə) |
| 5 | Scripts (run_local, check_environment, generate_openapi, smoke_test, perf_test) | DONE |
| 6 | Frontend/backup/E2E testləri | DONE |
| 7 | Sənədlər: ADR-001..005, ui_audit, ui_test_checklist, integration_contracts, requirements_traceability, defense_guide, deployment | DONE |
| 8 | `README.md` genişləndirilməsi (mövcud məzmun saxlanılıb) | DONE |
| 9 | `docs/ali/verification_report.md` | DONE |
| 10 | `scripts/generate_ali_report.py` | DONE (icra olundu, hesabat evidence-dədir) |

## 2026-12-15 — §8.2 statik audit (bu checkout)
- §8.2 tələbləri (A-01…A-42, `requirements_traceability.md`) faktiki fayllarla tutuşduruldu: hamısının icra faylı mövcuddur.
- Tapılan boşluq: `docs/api/openapi.{json,yaml}` Python 3.13-ün HTTP status ifadələrini ("Content Too Large",
  "Unprocessable Content") daşıyırdı; Python 3.12-də (komanda CI-si / GPU server) `generate_openapi.py --check` uğursuz olardı.
  Düzəliş: `backend/app/main.py::ERROR_RESPONSES` açıq `description`-lar alır; hər iki contract faylında 26 endpoint × 8 cavab
  (208 yer) eyni mətnlə yeniləndi. Komanda repo-sundakı (NEURALCOMPACT, `dc008a3`) düzəlişlə eynidir.
- **Bu sessiyada Python icrası icazə tələb etdi və işə salınmadı** — pytest, smoke və replay yoxlaması YENİDƏN İCRA OLUNMAYIB.
  Yoxlamaq üçün: `python scripts/generate_openapi.py --check`, `python -m pytest tests/backend/test_api_contract.py -q`,
  `python -m pytest -q`, `python scripts/smoke_test.py`.

## 2026-12-16 — Java backend, premium UI, Fizi AI, ictimai giriş

Faktiki yoxlamalar (bu kompüterdə icra olunub):
- `mvn test` (backend/) → **59/59** (gateway EdgeSecurityFilter 8, research-service 44: PathSecurity 21, Redactor 3,
  ReasoningSplitter 3, ConversationStore 4, ApiContract 13; user-service 4, score-service 3).
- `npm test` (Vitest) → **11/11**; `npx tsc --noEmit` → təmiz.
- `python -m pytest -q` → **285 passed**.
- `scripts/compare_backends.py` → Python (8000) vs Java (8083): **86/86 eyni** cavab (fixture data).
- Headless Chrome (Playwright) ilə 1440/768/390 px ekran görüntüləri: horizontal overflow yoxdur, konsol xətası yoxdur.
- Fizi maskotu: göz kursoru izləyir, klik → 12 ulduz (1.4 s-də yox olur), mini panel açılır, “thinking” hissəcikləri,
  cavab sonrası “success” ulduzları; qwen3:30b (Ollama) ilə real cavab.
- Cloudflare Quick Tunnel: `/api/health` 200; açarsız `/api/runs` 401; `/actuator/*`, `/` 404; açarla cancel/submit 403.
- `api/proxy.ts` (Vercel funksiyası) lokal Node-da tunelə qarşı: runs 200, traversal 400, cancel 403,
  Fizi SSE axını 77 ms-də ilk bayt (meta/status/thinking/delta/done).

| # | Mərhələ | Status |
|---|---------|--------|
| 11 | `backend/research-service` (Spring Boot): bütün köhnə endpointlər + Fizi söhbətləri (SSE), OpenAPI `/docs` | DONE |
| 12 | `backend/python_bridge` (127.0.0.1:8001, token): agent, job gateway, config validation | DONE |
| 13 | Gateway edge security (proxy açarı, rate limit, uzaqdan job control qadağası) | DONE |
| 14 | Frontend: orijinal ağ UI (commit 7fa2c62) bərpa olundu; yalnız Fizi AI nav elementi, `/fizi` səhifəsi və maskot əlavə edildi | DONE |
| 15 | Fizi AI səhifəsi (markdown, KaTeX, kod, tarixçə, stop/retry/copy, tool status, provenance) | DONE |
| 16 | Fizi maskotu (idle/hover/click/thinking/success/error, reduced-motion, gizlətmə) | DONE |
| 17 | Device workspace | GERİ ALINDI — orijinal Device Library saxlanılır; köhnə iş `%USERPROFILE%\CompactAI\backups\ui-redesign-2026-12-16`-də |
| 18 | Launcher `CompactAI.cmd` (start/stop/status/tunnel, -Tunnel/-Deploy/-Build) | DONE |
| 19 | Cloudflare Quick Tunnel | DONE (müvəqqəti URL) |
| 20 | Vercel deploy | BLOCKED — `vercel login` tələb olunur |

Qeydlər:
- Python FastAPI backend (`backend/app`) silinməyib; müqayisə və köhnə testlər üçün saxlanılır.
- 2026-12-16: istifadəçinin tələbi ilə tünd redizayn ləğv edildi; orijinal səhifələr (Home, Workspace, Benchmarks, Exports və s.) HEAD-dən olduğu kimi bərpa olundu. Redizayn nüsxəsi: `%USERPROFILE%\CompactAI\backups\ui-redesign-2026-12-16`. Vercel deploy istifadəçi bərpa olunmuş UI-ni təsdiqləyənə qədər gözləyir.
- Quick Tunnel URL-i hər başlatmada dəyişir → `CompactAI.cmd start -Tunnel -Deploy`. Sabit URL üçün Cloudflare-də öz domen lazımdır.

## 2026-12-16 (axşam) — materials inteqrasiyası, lokal Qwen, RAG

Faktiki yoxlamalar:
- `mvn test` (backend/) → hamısı keçir (research-service: +KnowledgeStoreTest 8, ChatMlOllamaTest 7, GroundingTest 2).
- `python -m pytest -q` → **288 passed** (yeni `tests/test_knowledge_ingest.py` 3).
- Vitest **11/11**, `tsc` təmiz, Device Library 1440/390 px: overflow yoxdur, konsol xətası yoxdur.
- `materials/` (21 fayl) → `%USERPROFILE%\CompactAI\data\knowledge.db`: 179 parça, 11 dataset, 0 xəta; dəyişməyən təkrar indeks ≈0.1 s. Mənbə fayllar dəyişdirilmir.
- Device Library: RRAM, GAA-FET, TFT, FeRAM, MTJ, GaN PA üçün real CSV əyriləri (fayldakı dəyərlər, yalnız seyrəkləşdirilmiş); FinFET üçün materials-da məlumat yoxdur (açıq göstərilir). Verilog-A: yalnız notebook çıxışında “Exported …va” kimi qeyd olunanlar; `.va` faylları materials-da yoxdur.
- Fizi real suallar (cavablar mənbə ilə yoxlanılıb):
  - PiRNN W=10 nm TL: R² 0.9702, log10-RMSE 0.2214 dec, zero-shot R² 0.8405 → `PiRNN_final.ipynb` cell 12 output ✔
  - GAA (15,3,1) Vgs=Vds=0.5 V: Ids 2.3618e-05 A (`query_dataset`) → CSV sətri ✔
  - MTJ conditional spline flow NLL 0.6799 → cell 10 output ✔
  - TFT dataset (2940 sətir, Vgs −10..20 V, W 10 µm, tox 65 nm) ✔; PiGRU 3,217 parametr ✔

Performans (GPU yoxdur: Intel UHD; CPU i7-13620H, 31.7 GB RAM; qwen3:30b Q4_K_M ≈15–18 GB RAM):
- Ümumi sual (materials yox): ilk token 1.3–2.2 s, cavab 2–8 s, 13–23 token/s.
- Materials suallar: ilk token 25–80 s — səbəb yeni prompt tokenlərinin CPU-da 30–60 t/s emalıdır (≈1000 token kontekst); keşlənmiş prefiks ≈12 000 t/s.
- Soyuq start (model yükləmə + sistem prefiksi): 22–68 s, research-service açılanda avtomatik isinmə edir.
- Qwen3-30B-A3B-**Thinking**-2507 həmişə mühakimə yazır; həll: raw ChatML ilə bağlı `<think></think>` bloku (sürətli rejim), mürəkkəb suallarda büdcəli mühakimə (`/deep`), sızan mühakimə “thinking” axınına yönləndirilir.

Məhdudiyyətlər:
- Ən böyük sürət amili GPU-nun olmamasıdır; daha kiçik model (məs. qwen3:4b-instruct) yükləmək sürəti artırar, amma icazəsiz yüklənməyib.
- Model bəzən oxşar sətirləri qarışdıra bilər (məs. qonşu qrupun diapazonu); dəqiq nöqtələr üçün `query_dataset` istifadə edilir və cavablardakı ədədlər mənbələrlə avtomatik yoxlanılır.

## Xarici asılılıqlar (pending / blocked)
- Ruslan: `agent.loop.run_agent`, agent worker (file bridge), `slurm.gateway`, `jobs.db`, `ExperimentConfig` — adapterlər test double ilə yoxlanılıb.
- Polad/Tural/Samur: real `benchmark.json`, `physics_report.json`, `metrics.jsonl`, curves, `export/`, `spice/`.
- F-07 JupyterLab proxy testi, real backup (token), 5 günlük backup, real run ilə 3 ardıcıl demo, real replay.
- Vercel hesabına giriş (`npx vercel login`) və `compactai` layihə adının mövcudluğu.
- Sabit tunel hostu üçün Cloudflare-də idarə olunan domen (alınmayıb; təsdiq olmadan alınmayacaq).

## 2026-12-16 (night): device workspaces from materials, Fizi reasoning fix

### Device workspaces (`/devices/:id`)
- New page `src/pages/DeviceWorkspace.tsx`, built from the existing styles only. It is reached from Device Library ("Materials" / "Open …") and from a "Device data" section at the end of the Physics Lab.
- Tabs appear only when the materials support them:
  - **Overview:** files, structure parameters, and a capability list stating what is missing (no trained weights, no .va files, no C–V data, no SPICE).
  - **Data:** interactive plots, a column/unit table, and per-group CSV download.
  - **Analysis:** deterministic, parameterised computations in `backend/knowledge/analysis.py`, run through the bridge `POST /internal/materials/analysis` and exposed at `GET /api/materials/datasets/{id}/analysis`. Results are tables and curves, with JSON export.
  - **Model:** notebook sections, with KaTeX.
  - **Training:** epoch metrics parsed from the notebooks' printed logs.
  - **Recorded results:** notebook outputs.
  - **Figures:** notebook PNG outputs and material images via `GET /api/materials/figures/{id}`, with id-validated, contained paths.
- The GAA FoMs reproduce the notebook's `extract_foms` record for (15, 3, 1): Vth,sat 0.1288 V, DIBL 2.888 mV/V, SS 61.52 mV/dec, Ion 23.62 µA. This is covered by `tests/test_materials_analysis.py`.

### Fizi
- **Reasoning leak:** the root cause was that FiziService promoted the reasoning text to the answer when the model produced no answer, and the thinking text was also streamed to the UI.
  - Both paths are removed.
  - `AnswerFilter` now holds back the first sentence, detects reasoning-style openings, retracts it and regenerates with the leaked text closed inside `<think>`. If the regeneration also leaks, the answer is withheld.
  - `</think>` tags split across chunks are handled.
  - The UI no longer renders any thinking text.
- **New friendly persona prompt.** Small talk skips retrieval.
- **Citations:** an [S#] reference that points at a passage not given to the model is removed.
- **New tool `materials_overview`.** `list_experiments` now says explicitly when every run is a development fixture.
- **Measured (CPU only, about 2 GB RAM free):**

  | Question | First words | Total |
  |---|---|---|
  | Greetings, "I hate you" | 1.4–2.5 s | 4–5 s |
  | Joke (first time) | 32 s | 34 s |
  | "What is a FinFET?" | 4.7–8.5 s | 16–20 s |
  | "Explain DIBL" (retrieval) | 38 s | 69 s |
  | Device list | 24 s | 33 s |
  | Results overview (about 1,000 tokens of output) | 11 s | 324 s |

  No reasoning appeared in any of the 8 test conversations, in the stream or in the stored message. Every number in the results-overview answer was checked against the notebook outputs.

### Tests
- **Java:** 85 / 85 (research-service 70).
- **Python:** in `.venv`, the contract, UI, knowledge and analysis tests pass (72). On the full run 289 passed; the 2 failures happen only under anaconda's older Streamlit and pydantic, not in the project venv.
- **Frontend:** vitest 11 / 11; tsc clean.
