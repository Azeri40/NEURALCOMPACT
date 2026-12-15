# Fərdi müdafiəyə hazırlıq — Əli Hüseynli (UI Integration & Backend Lead)

Bu bələdçi əzbərləmək üçün deyil: hər cavab **kodda harada** olduğunu göstərir ki, müdafiədə faylı açıb izah edə biləsən.
Faylları açaraq oxu: əvvəl `backend/app/main.py`, sonra `storage.py`, `services/chat_service.py`, `frontend/views/dashboard.py`.

---

## 1. Arxitektura bir cümlədə

**Streamlit UI → (HTTP, `frontend/api_client.py::ApiClient`) → FastAPI backend (`backend/app/main.py::create_app`) →
read-only `RunStore` (`runs/`), read-only `jobs.db`, agent adapteri və Gateway adapteri.** UI heç vaxt faylı özü oxumur
(`tests/frontend/test_no_hardcoded_metrics.py::test_frontend_reads_data_only_through_the_api` bunu yoxlayır).

```
İstifadəçi ─► Streamlit (frontend/views/*) ─► ApiClient ─► FastAPI routers ─► services ─┬─► RunStore ─► runs/<run_id>/ (read-only)
                                                                                       ├─► JobsDbReader ─► slurm/jobs.db (mode=ro)
                                                                                       ├─► Agent adapter ─► run_agent / HTTP / agent/inbox→outbox
                                                                                       └─► Gateway adapter ─► slurm.gateway (cancel/submit/budget)
```

## 2. Əsas modullar (nə edir, harada)

| Modul | Rolu | Əsas simvollar |
|-------|------|----------------|
| `backend/app/main.py` | App factory, error handler-lər, CORS, router-lər | `create_app(settings, agent=, gateway=)` |
| `backend/app/settings.py` | Env konfiqurasiyası, təhlükəsiz default-lar | `Settings` (validator-lar: dev agent yalnız development-də; qeyri-lokal host → `API_TOKEN` məcburi) |
| `backend/app/dependencies.py` | DI konteyneri, auth | `Container`, `build_container`, `require_auth` (`hmac.compare_digest`) |
| `backend/app/middleware.py` | Request ID, ölçü limiti, təhlükəsizlik header-ləri, JSON log | `RequestContextMiddleware`, `JsonFormatter` |
| `backend/app/schemas.py` | Pydantic v2 contract-ları | `MetricValue`, `Provenance`, `RunSummary`, `ChatResponse`, … |
| `backend/app/storage.py` | Read-only Results Storage | `RunStore.list_runs/get_run/read_artifact/read_jsonl/manifest` |
| `backend/app/security.py` | Path validasiyası, secret redaksiyası | `validate_relative_path`, `resolve_within`, `redact_text` |
| `backend/app/services/*` | Biznes məntiqi | `RunService`, `MetricsService`, `ChatService`, `JobService`, `ComparisonService`, `ReplayService` |
| `backend/app/adapters/agent.py` | Ruslanın agentinə 5 rejimdə qoşulma | `DirectAgent`, `HttpAgent`, `FileBridgeAgent`, `DevelopmentAgent`, `DisabledAgent` |
| `backend/app/adapters/job_gateway.py` | `jobs.db` + Gateway | `JobsDbReader`, `DirectGateway`, `DisabledGateway` |
| `frontend/` | Streamlit UI | `app.py`, `navigation.py`, `views/*`, `charts/*`, `components/*` |
| `scripts/pull_backup.py` | Off-server backup | `pull_backup(since, dest)`, `JupyterContents` |

## 3. Data axını: sualdan dashboard-a

1. İstifadəçi AI Workspace-də sual yazır → `frontend/views/chat.py::ask` → `ApiClient.chat` (`client_request_id` ilə).
2. `POST /chat` → `routers/chat.py` → `ChatService.chat` → agent adapteri (`AGENT_MODE`).
3. Agent tool-ları çağırır; cavab `normalize_agent_result` ilə yoxlanılır (mətn, trace siyahısı, run/job ID-lər toplanır, secret-lər redaktə olunur).
4. `ground_answer` mətndəki hər rəqəmi tool müşahidələri + artifact dəyərləri ilə müqayisə edir → `answer_trust`.
5. Cavabdakı hər run üçün **result card** birbaşa artifact-lardan qurulur (`MetricsService.benchmark`), LLM mətnindən yox.
6. UI: badge (“grounded” / “UNVERIFIED”), tool trace, result card, run düymələri → Results Dashboard (`?run=<id>`).
7. Dashboard bütün dəyərləri yenidən API-dən alır; hər dəyərin altında `Source: <run_id>/<artifact> · sha256`.

Test: `tests/integration/test_end_to_end.py::test_question_to_dashboard`.

---

## 4. PDF §20-nin 10 rəsmi sualı

### S1. Mövcud UI-ni necə inteqrasiya etdin?
Əvvəl audit etdim (`docs/ui_audit.md`): React/TS UI-də elmi rəqəm yox idi, backend Java idi və PDF-in API-sini təmin etmirdi.
Python-only tələbinə görə UI-ni Streamlit-ə köçürdüm, amma vizual kimliyi saxladım: palitra `.streamlit/config.toml`-da
(ink `#171717`, canvas `#fafaf7`), loqo `frontend/assets/compactai_mark.svg`, naviqasiya adları `frontend/navigation.py`-da.
Köhnə kod silinmədi (ADR-001). Bütün data bir qatdan keçir: `frontend/api_client.py::ApiClient`.

### S2. Göstərilən elmi rəqəmin real olduğunu necə sübut edirsən?
Üç qat:
1. **Mənbə:** hər rəqəm `MetricValue.provenance`-ə malikdir: `run_id`, `artifact`, JSON açarı və oxunan byte-ların `sha256`-sı
   (`storage.py::RunStore._provenance`). UI onu göstərir (`components/provenance.py::provenance_text`). İstənilən rəqəmi
   `sha256sum runs/<id>/benchmark.json` ilə yoxlamaq olar.
2. **Agent mətni:** `services/chat_service.py::ground_answer` mətndən rəqəmləri çıxarır (`extract_numbers`, run ID-lər
   çıxarılmaqla) və tool müşahidələri/artifact-larla müqayisə edir (`is_grounded`: 0.5% nisbi tolerans; vahid çevirmələri
   ×100/×1000 yalnız 0.05% ilə — saxta “99.7”-nin təsadüfən uyğun gəlməsinin qarşısını almaq üçün). Uyğun gəlməyən rəqəm
   varsa cavab “UNVERIFIED” olur və rəqəmlər sadalanır.
3. **Deterministik kartlar:** rəqəmlər result card-larda yalnız artifact-dan göstərilir; LLM-in yazdığı rəqəm heç vaxt “verified” kartına düşmür
   (`test_fabricated_number_is_flagged_and_never_a_verified_card`).
Üstəlik UI kodunda hardcoded rəqəm yoxdur — `test_no_hardcoded_metrics.py` AST ilə yoxlayır. Çatışmayan dəyər `null` → “Not available” (heç vaxt 0).

### S3. Niyə FastAPI və backend harada işləyir?
FastAPI: Pydantic v2 ilə request/response validasiyası, avtomatik OpenAPI (contract-ın sahibi mənəm → `scripts/generate_openapi.py`
ilə commit olunmuş `docs/api/openapi.yaml` həmişə kodla eynidir, test bunu yoxlayır), dependency injection (`Container`),
streaming fayl cavabları. Yüngüldür — PyTorch import etmir, JupyterLab-ın 1 CPU/6 GB limitinə sığır.
Harada: iki variant (F-07, `docs/ali/deployment.md`): (a) JupyterLab-da `127.0.0.1:8000` + `/team17/proxy/8000/` — proxy varsa;
(b) laptopda, `runs/`-un backup nüsxəsi üzərində. Default `127.0.0.1`; qeyri-lokal host `API_TOKEN` olmadan başlamır.
F-07-nin real nəticəsi hələ yoxdur (server girişi tələb edir) — bunu açıq deyirəm.

### S4. Uzun training job-larının statusunu necə göstərirsən?
`jobs.db` (Ruslanın Gateway ledger-i) read-only oxunur: `adapters/job_gateway.py::JobsDbReader` (`mode=ro` + `PRAGMA query_only`, sxem runtime-da yoxlanılır).
Status `JobService._job_state` ilə normallaşdırılır (Slurm `PENDING` → queued, `OUT_OF_MEMORY` → out_of_memory, …),
squeue səbəbləri insan dilində izah olunur (`REASON_EXPLANATIONS`, məs. AssocGrpGRES = “slice artıq istifadədədir”).
UI-də `st.fragment(run_every=POLL_INTERVAL_S)` — **yalnız aktiv job üçün** hər 5 s yenilənir (`views/jobs.py::job_panel`,
`views/dashboard.py::render_training`); bitmiş job-lar poll olunmur. “Refresh now” düyməsi var. Progress yalnız
`metrics.jsonl`-dakı epoch və `config.yaml:epochs` hər ikisi məlum olduqda göstərilir — əks halda “Progress unknown”.

### S5. Path traversal-ın qarşısını necə alırsan?
İki mərhələ (`backend/app/security.py`):
1. **Sintaktik** `validate_relative_path`: NUL, `\`, `%` (double-encoding), `:` (drive/ADS), `~`, idarə simvolları, `/` ilə başlama,
   `.`/`..`/boş komponent, gizli fayllar, Windows reserved adları (CON, NUL…), dərinlik >6 — rədd.
2. **Fayl sistemi** `resolve_within`: hər komponent `lstat` ilə yoxlanılır — symlink/junction rədd; nəticə root daxilində olmalıdır.
Əlavə: run ID regex ilə yoxlanılır, yalnız allowlist uzantılar serve olunur, checkpoint/pickle heç vaxt (`NON_SERVABLE_EXTENSIONS`),
xəta mesajlarında fayl sistemi yolu yoxdur. Testlər: `tests/security/test_security.py::test_artifact_endpoint_rejects_attacks`
(13 hücum yolu), `test_storage.py::test_symlink_escape_rejected`.

### S6. Niyə loqarifmik I–V qrafikləri vacibdir?
Tranzistor cərəyanı subthreshold-dan on-state-ə 8+ dekada dəyişir (~1e-12 A → 1e-4 A). Xətti oxda subthreshold bölgə sıfır
xətti kimi görünür və orada model xətası (SS, Ioff üçün kritik) görünmür. Log ox hər dekadanı eyni çəkidə göstərir.
İcra: `frontend/charts/iv_curves.py::iv_figure` log rejimdə `|Id|` çəkir (xətti rejimdə işarə saxlanılır), sıfır/NaN nöqtələri
**atır və sayır** (`positive_for_log`), süni “floor” qoymur; reference mavi solid, model narıncı kəsik + marker (rəng tək daşıyıcı deyil).
Residual və parity qrafikləri də var.

### S7. Replay-i etik cəhətdən necə təqdim edirsən?
Replay yalnız **tamamlanmış** run üçündür (başqası → 409). Ekranın yuxarısında böyük qırmızı etiket:
“**REPLAY — Previously completed experiment.**”, run ID və orijinal icra tarixləri (`views/replay.py`). Hadisələr yalnız qeyd
olunmuş fayllardan qurulur (`services/replay_service.py`: config → agent_trace → metrics.jsonl → physics → benchmark → export → spice);
tool trace yoxdursa “not recorded” deyilir, uydurulmur. Replay heç nə train etmir, LLM və GPU tələb etmir
(`test_offline_replay_without_agent_or_gateway` fayl sisteminin dəyişmədiyini yoxlayır). Fixture run-lar əlavə “DEVELOPMENT / TEST FIXTURE” banneri daşıyır.

### S8. Backup sistemi necə işləyir?
Server backup etmir, ona görə: (1) serverdə `scripts/make_backup_manifest.py` `backups/manifests/<run_id>.json`-a SHA-256 yazır
(`runs/`-a toxunmur); (2) laptopda `scripts/pull_backup.py::pull_backup(since, dest)` Jupyter Contents API ilə yalnız `runs/`
və manifestləri oxuyur (yalnız GET), faylı `.part`-a stream edir, Range ilə davam etdirir, hash-i manifestlə müqayisə edir:
`verified` / `unverified` (manifest yoxdur — yalnız lokal hash məlumdur, “verified” demirik) / `failed`. Uyğunsuz byte-lar
atılır, verified nüsxə heç vaxt korlanmış data ilə əvəz olunmur. `backup_log.csv` hər faylı yazır; token loga düşmür.
`scripts/verify_backup.py --sample 3 --remote` PDF testini (3 təsadüfi fayl) edir. Gündəlik: Task Scheduler/cron (`docs/ali/deployment.md`).
5 günlük kriteriya real icra tələb edir — hələ pending.

### S9. Niyə agentin tool trace-ini göstərirsən?
Şəffaflıq (textbook §45.2): istifadəçi agentin **hansı tool-u hansı arqumentlə** çağırdığını və **nə müşahidə etdiyini** görür, yəni
cavabdakı rəqəmin haradan gəldiyini yoxlaya bilir. Səhv tool seçimi və ya reddedilmiş config də görünür (status `rejected`).
`components/tool_trace.py::tool_trace`; trace `normalize_trace_item` ilə ölçüsü məhdudlaşdırılır (20 000 simvol) və secret-lər redaktə olunur.

### S10. UI failed job-ları və bitmiş GPU büdcəsini necə idarə edir?
- Failed/timeout/OOM run: dashboard-da qırmızı xəbərdarlıq, nəticələrin natamam ola biləcəyi deyilir; Jobs səhifəsində
  səbəbə görə mesaj (`TERMINAL_MESSAGES`: timeout → checkpoint-dən davam, OOM → batch-i azalt) və redaktə olunmuş log tail.
- Korlanmış artifact: `CorruptArtifactError` → “artifact_unreadable”, rəqəm göstərilmir.
- Büdcə: yalnız Gateway-in real dəyəri (`/jobs/budget`); ≤0 → “GPU budget exhausted — new training jobs will be refused by the Gateway.”
  Gateway yoxdursa büdcə “not connected” deyilir, uydurulmur.
- Agent/Gateway/backend əlçatmazdırsa, aydın mesaj və ipucu (`components/error_panel.py::HINTS`); qalan səhifələr işləyir.
- Retry: chat timeout-da eyni `client_request_id` ilə — dublikat job yaranmır.

---

## 5. Əlavə texniki suallar (implementasiyaya əsaslanan)

**S11. Niyə modular monolith, mikroservis yox?** Bir nəfərin 75–90 saatlıq scope-u; servis sərhədləri (router → service → adapter)
paket daxilində aydındır və DI ilə test olunur (`create_app(agent=..., gateway=...)`). Ayrı prosesə ehtiyac yalnız agent worker-dədir (file bridge).

**S12. Agent çökərsə nə olur? Niyə “fake success” fallback yoxdur?** `DirectAgent` istisnanı 502-yə, timeout-u 504-ə çevirir;
import alınmazsa 503 “Agent unavailable — live integration is not currently connected.” Saxta cavab real nəticə kimi görünə bilərdi —
bu, layihənin əsas prinsipini pozardı. `dev` adapter yalnız `COMPACTAI_MODE=development`-də işləyir (`Settings` validatoru).

**S13. Ruslanın `run_agent` imzası dəyişərsə?** `DirectAgent` `inspect.signature` ilə yalnız qəbul olunan arqumentləri ötürür
(`question`, `session`, `session_id`, `history`); nəticə dict/Pydantic/dataclass ola bilər və alias-lar qəbul olunur (`normalize_agent_result`).

**S14. File bridge-də race condition-ların qarşısını necə alırsan?** Atomik yazı: `.tmp` faylı + `os.replace` (`atomic_write_json`);
oxuyan tərəf yarımçıq JSON-u “hələ hazır deyil” sayır; `request_id` uyğunsuzluğu 502; eyni request ID ikinci dəfə inbox-a yazılmır;
polling məhduddur (≤25 s, sonra `pending` + `GET /chat/{id}`).

**S15. `jobs.db`-yə niyə yazmırsan?** O, Ruslanın ledger-idir; ikinci yazıçı onun büdcə uçotunu poza bilər. Read-only URI
(`file:…?mode=ro`) + `PRAGMA query_only`; test `DELETE`-in alınmadığını yoxlayır (`test_jobs_db_reader_is_read_only`).
Ləğv yalnız Gateway-in `cancel(job_id, requester)` funksiyası ilə və yalnız öz aktiv job-un üçün (`JobService.cancel_run`).

**S16. SQL injection riski yoxdurmu (dinamik sütun adları)?** Cədvəl adı `_SQL_IDENTIFIER` regex-indən keçməlidir, sütun adları
bizim sabit `COLUMN_ALIASES`-ə (case-insensitive) bərabər olmalıdır; sorğuda istifadəçi datası yoxdur və baza read-only açılır.

**S17. Böyük `metrics.jsonl` faylları yaddaşı doldurmazmı?** `RunStore.read_jsonl` faylın yalnız son 16 MiB-ni oxuyur (tail),
yarımçıq son sətri atır və sayır; `RunService.loss` ≤5000 nöqtəyə seyrəldir, son nöqtəni saxlayır. CSV sətir limiti, JSON ölçü limiti var; artifact endirmə stream olunur.

**S18. Cache stale data göstərməzmi?** Run summary cache-i faylların `(mtime, size)` imzası ilə açarlanır və TTL 2 s-dir —
fayl dəyişən kimi yenidən oxunur. Provenance hash-i hər oxunuşda yenidən hesablanır.

**S19. Müqayisə səhifəsi niyə model sıralamır?** Fərqli dataset hash-i, protokol, template və ya reference model olan run-ları
sıralamaq elmi cəhətdən yanlış olardı. `ComparisonService` belə hallarda `comparable=false` və xəbərdarlıqlar qaytarır; rənglər
seçim sırasına bağlıdır, “ən yaxşı”ya yox (`charts/comparison.py::run_colors`).

**S20. RRAM run-ı üçün Vth/SS niyə göstərilmir?** `device_family: rram` olduqda FinFET FoM-ları `not_applicable` qaytarılır
(PDF §18.1); RRAM öz FoM-larını (`r_lrs`, `r_hrs`, `ron_roff`) alır. UI “Not applicable” yazır, 0 yox.

**S21. Secret-lər necə qorunur?** `.env` gitignore-dadır, `.env.example`-də dəyər yoxdur; `redact_text` token/Bearer/PEM/`sk-…`/`?token=` nümunələrini
maskalayır (agent cavabı, log tail, config, backup log); Settings səhifəsi token-in yalnız “configured: True/False” olduğunu deyir;
backup URL-də token qadağandır. Auth: `API_TOKEN` varsa bütün endpoint-lər (health xaric) `Bearer` tələb edir, müqayisə `hmac.compare_digest`.

**S22. Test strategiyası və coverage?** 285 test: unit (storage, services), contract (jsonschema ilə canlı OpenAPI-yə qarşı),
security, integration (agent/gateway test double-ları, MockTransport), Streamlit AppTest, backup (saxta Jupyter server), E2E.
Backend coverage 93.3%, ümumi 82.8% (ölçülmüş; `docs/ali/verification_report.md`). Test double-lar açıq etiketlidir və real modulların yerinə “verified” sayılmır.

---

## 6. Demo ssenarisi (PDF §19) və fallback

1. Home: sistem statusu (real komponentlər), run sayları.
2. AI Workspace: “Build an ASAP7-type n-FinFET hard-PCNN model, compare Vth, SS and DIBL against BSIM-CMG, and provide Verilog-A.”
   → tool trace → job ID → Jobs səhifəsində polling.
3. Dashboard: loss, I–V (log ↔ linear keçid), physics, FoM (BSIM-CMG ilə), Verilog-A yüklə, SPICE.
4. Hər rəqəmin altındakı `Source … sha256` → terminalda `sha256sum` ilə eyni olduğunu göstər.
5. Fallback A (LLM yoxdur): “Structured experiment” formu → validasiya → (təsdiq checkbox-u ilə) Gateway-ə submit.
6. Fallback B (GPU növbəsi uzundur): `/?replay=<run_id>` — REPLAY etiketi ilə tamamlanmış run.

**Status:** real run-larla 3 ardıcıl məşq hələ edilməyib (komandanın artifact-ları gözlənilir).
